import type { AddressInfo } from "node:net";
import type { Client } from "openapi-fetch";
import { type WebSocket as ServerSocket, WebSocketServer } from "ws";

import {
  AbortError,
  ClientError,
  RenderError,
  SandboxExecStreamError,
  SandboxSessionUnsupportedError,
} from "../errors.js";
import type { paths } from "../generated/schema.js";
import { SandboxesClient } from "./index.js";

type ClientMessage = { type: string; command?: string; signal?: string };

/** What the fake sandbox saw from the client. */
type Seen = {
  protocol: string;
  authorization?: string;
  messages: ClientMessage[];
  stdinFrames: Buffer[];
  closed: Promise<void>;
};

type Behavior = (socket: ServerSocket, seen: Seen) => void;

function send(socket: ServerSocket, message: object): void {
  socket.send(JSON.stringify(message));
}

function exit(socket: ServerSocket, exitCode: number, signal?: string): void {
  send(socket, { type: "exit", exit_code: exitCode, ...(signal ? { signal } : {}) });
  socket.close(1000);
}

/** Echoes stdin to stdout like `cat`, and exits 0 when stdin closes. */
const cat: Behavior = (socket, seen) => {
  socket.on("message", (data: Buffer, isBinary) => {
    if (isBinary) {
      seen.stdinFrames.push(data);
      socket.send(Buffer.concat([Buffer.of(1), data.subarray(1)]));
      return;
    }
    const message = JSON.parse(data.toString()) as ClientMessage;
    if (message.type === "start") {
      send(socket, { type: "started", execution_id: "exe-abc123" });
    } else if (message.type === "close_stdin") {
      exit(socket, 0);
    } else if (message.type === "signal") {
      exit(socket, -1, message.signal);
    }
  });
};

async function startFakeSandbox(
  behavior: Behavior,
  options: { rejectStatus?: number; rejectBody?: string } = {},
): Promise<{ url: string; seen: Seen }> {
  let resolveClosed!: () => void;
  const seen: Seen = {
    protocol: "",
    messages: [],
    stdinFrames: [],
    closed: new Promise((resolve) => {
      resolveClosed = resolve;
    }),
  };
  const server = new WebSocketServer({
    port: 0,
    handleProtocols: (protocols) =>
      protocols.has("render.sandbox-exec.v1") ? "render.sandbox-exec.v1" : false,
    verifyClient: (info, done) => {
      seen.authorization = info.req.headers.authorization;
      if (options.rejectStatus) {
        done(false, options.rejectStatus, options.rejectBody);
        return;
      }
      done(true);
    },
  });
  server.on("connection", (socket) => {
    seen.protocol = socket.protocol;
    socket.on("message", (data: Buffer, isBinary) => {
      if (!isBinary) seen.messages.push(JSON.parse(data.toString()));
    });
    socket.on("close", () => resolveClosed());
    behavior(socket, seen);
  });
  await new Promise((resolve) => server.once("listening", resolve));
  onTestFinished(() => new Promise<void>((resolve) => server.close(() => resolve())));
  const { port } = server.address() as AddressInfo;
  return { url: `http://127.0.0.1:${port}/runs/session`, seen };
}

function clientFor(url: string): { client: SandboxesClient; post: ReturnType<typeof vi.fn> } {
  const post = vi.fn().mockResolvedValue({
    data: { executionId: "exe-abc123", token: "connect-token", uri: url, method: "GET" },
    error: undefined,
    response: new Response(null, { status: 201 }),
  });
  return {
    client: new SandboxesClient({ POST: post } as unknown as Client<paths>, "tea-test"),
    post,
  };
}

describe("spawn", () => {
  it("mints a session token and starts the command", async () => {
    const { url, seen } = await startFakeSandbox(cat);
    const { client, post } = clientFor(url);

    const proc = await client.spawn("sbx-123", "cat", { ownerId: "tea-test" });

    expect(proc.id).toBe("exe-abc123");
    expect(post).toHaveBeenCalledWith("/sandboxes/{sandboxId}/runs/{operation}/token", {
      params: {
        path: { sandboxId: "sbx-123", operation: "session" },
        query: { ownerId: "tea-test" },
      },
    });
    expect(seen.protocol).toBe("render.sandbox-exec.v1");
    expect(seen.authorization).toBe("Bearer connect-token");
    expect(seen.messages[0]).toEqual({ type: "start", command: "cat" });
    proc.close();
  });

  it("writes stdin, closes it, and returns the output", async () => {
    const { url } = await startFakeSandbox(cat);
    const { client } = clientFor(url);
    const chunks: string[] = [];

    const proc = await client.spawn("sbx-123", "cat", {
      onStdout: (chunk) => chunks.push(Buffer.from(chunk).toString()),
    });
    await proc.sendStdin("hello\n");
    await proc.closeStdin();
    await proc.closeStdin();

    await expect(proc.wait()).resolves.toEqual({ exitCode: 0, stdout: "hello\n", stderr: "" });
    expect(chunks).toEqual(["hello\n"]);
  });

  it("keeps binary bytes intact both ways", async () => {
    const { url } = await startFakeSandbox(cat);
    const { client } = clientFor(url);
    const bytes = Uint8Array.from({ length: 256 }, (_, i) => i);
    const received: Buffer[] = [];

    const proc = await client.spawn("sbx-123", "cat", {
      onStdout: (chunk) => received.push(Buffer.from(chunk)),
      captureOutput: false,
    });
    await proc.sendStdin(bytes);
    await proc.closeStdin();

    const result = await proc.wait();
    expect(Buffer.concat(received)).toEqual(Buffer.from(bytes));
    expect(result.stdout).toBe("");
  });

  it("splits large stdin into messages the sandbox accepts", async () => {
    const { url, seen } = await startFakeSandbox(cat);
    const { client } = clientFor(url);
    const data = Buffer.alloc(1024 * 1024 + 7, "x");

    const proc = await client.spawn("sbx-123", "cat", { captureOutput: false });
    await proc.sendStdin(data);
    await proc.closeStdin();
    await proc.wait();

    expect(seen.stdinFrames.length).toBeGreaterThan(1);
    for (const frame of seen.stdinFrames) {
      expect(frame[0]).toBe(0);
      expect(frame.length).toBeLessThanOrEqual(256 * 1024 + 1);
    }
    expect(Buffer.concat(seen.stdinFrames.map((frame) => frame.subarray(1)))).toEqual(data);
  });

  it("routes stderr separately", async () => {
    const { url } = await startFakeSandbox((socket) => {
      socket.on("message", (_data: Buffer, isBinary) => {
        if (isBinary) return;
        send(socket, { type: "started", execution_id: "exe-abc123" });
        socket.send(Buffer.from([2, ...Buffer.from("oops\n")]));
        socket.send(Buffer.from([1, ...Buffer.from("fine\n")]));
        exit(socket, 3);
      });
    });
    const { client } = clientFor(url);
    const stderr: string[] = [];

    const proc = await client.spawn("sbx-123", "x", {
      onStderr: (chunk) => stderr.push(Buffer.from(chunk).toString()),
    });

    await expect(proc.wait()).resolves.toEqual({ exitCode: 3, stdout: "fine\n", stderr: "oops\n" });
    expect(stderr).toEqual(["oops\n"]);
  });

  it("sends signals and reports the one that ended the command", async () => {
    const { url, seen } = await startFakeSandbox(cat);
    const { client } = clientFor(url);

    const proc = await client.spawn("sbx-123", "sleep 30");
    // @ts-expect-error: checked at runtime too
    await expect(proc.kill("SIGNOPE")).rejects.toThrow(RenderError);
    await proc.kill("SIGTERM");

    await expect(proc.wait()).resolves.toMatchObject({ exitCode: -1, signal: "SIGTERM" });
    expect(seen.messages).toContainEqual({ type: "signal", signal: "SIGTERM" });
    await expect(proc.kill()).resolves.toBeUndefined();
  });

  it("rejects wait() when the sandbox reports an error", async () => {
    const { url } = await startFakeSandbox((socket) => {
      socket.on("message", () => {
        send(socket, { type: "error", message: "command is required" });
        socket.close(1000);
      });
    });
    const { client } = clientFor(url);

    await expect(client.spawn("sbx-123", "")).rejects.toThrow(SandboxExecStreamError);
  });

  it("rejects wait() when the connection drops without an exit", async () => {
    const { url } = await startFakeSandbox((socket) => {
      socket.on("message", (data: Buffer, isBinary) => {
        if (isBinary) return;
        if (JSON.parse(data.toString()).type === "start") {
          send(socket, { type: "started", execution_id: "exe-abc123" });
          socket.terminate();
        }
      });
    });
    const { client } = clientFor(url);

    const proc = await client.spawn("sbx-123", "cat");
    await expect(proc.wait()).rejects.toThrow("closed before the command exited");
    await expect(proc.sendStdin("late")).rejects.toThrow(RenderError);
  });

  it("returns a process that already exited when stopped before it started", async () => {
    const { url } = await startFakeSandbox((socket) => exit(socket, -1));
    const { client } = clientFor(url);

    const proc = await client.spawn("sbx-123", "cat");

    expect(proc.id).toBe("");
    await expect(proc.wait()).resolves.toMatchObject({ exitCode: -1 });
  });

  it("explains a sandbox that predates sessions", async () => {
    const { url } = await startFakeSandbox(cat, { rejectStatus: 501 });
    const { client } = clientFor(url);

    await expect(client.spawn("sbx-123", "cat")).rejects.toThrow(SandboxSessionUnsupportedError);
  });

  it("reports a reused token as a client error", async () => {
    const { url } = await startFakeSandbox(cat, {
      rejectStatus: 409,
      rejectBody: "execution ID was already used",
    });
    const { client } = clientFor(url);

    const err = await client.spawn("sbx-123", "cat").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ClientError);
    expect((err as ClientError).statusCode).toBe(409);
  });

  it("kills the command and closes the connection when aborted", async () => {
    const { url, seen } = await startFakeSandbox(cat);
    const { client } = clientFor(url);
    const controller = new AbortController();

    const proc = await client.spawn("sbx-123", "sleep 30", { signal: controller.signal });
    controller.abort();

    await expect(proc.wait()).rejects.toThrow(AbortError);
    await seen.closed;
    // The sandbox keeps a command running when its connection closes, so the kill must be sent.
    expect(seen.messages.at(-1)).toEqual({ type: "signal", signal: "SIGKILL" });
  });

  it("closing the process kills the command and closes the connection", async () => {
    const { url, seen } = await startFakeSandbox(cat);
    const { client } = clientFor(url);

    const proc = await client.spawn("sbx-123", "cat");
    proc.close();

    await seen.closed;
    expect(seen.messages.at(-1)).toEqual({ type: "signal", signal: "SIGKILL" });
    await expect(proc.wait()).rejects.toThrow("Sandbox process was closed.");
  });

  it("closing after the command exited sends no signal", async () => {
    const { url, seen } = await startFakeSandbox(cat);
    const { client } = clientFor(url);

    const proc = await client.spawn("sbx-123", "cat");
    await proc.closeStdin();
    await expect(proc.wait()).resolves.toMatchObject({ exitCode: 0 });
    proc.close();

    await seen.closed;
    expect(seen.messages).not.toContainEqual(expect.objectContaining({ type: "signal" }));
  });

  it("kills the command when aborted before startup completes", async () => {
    const controller = new AbortController();
    const { url, seen } = await startFakeSandbox((socket) => {
      socket.on("message", (data: Buffer) => {
        if (JSON.parse(data.toString()).type === "start") controller.abort();
      });
    });
    const { client } = clientFor(url);

    await expect(client.spawn("sbx-123", "cat", { signal: controller.signal })).rejects.toThrow(
      AbortError,
    );
    await seen.closed;
    expect(seen.messages.at(-1)).toEqual({ type: "signal", signal: "SIGKILL" });
  });

  it("kills the command when an output callback throws", async () => {
    const { url, seen } = await startFakeSandbox(cat);
    const { client } = clientFor(url);
    const error = new Error("output callback failed");

    const proc = await client.spawn("sbx-123", "cat", {
      onStdout: () => {
        throw error;
      },
    });
    await proc.sendStdin("hi");

    await expect(proc.wait()).rejects.toBe(error);
    await seen.closed;
    expect(seen.messages.at(-1)).toEqual({ type: "signal", signal: "SIGKILL" });
  });

  it("doesn't connect when already aborted", async () => {
    const { url } = await startFakeSandbox(cat);
    const { client, post } = clientFor(url);
    const controller = new AbortController();
    controller.abort();

    await expect(client.spawn("sbx-123", "cat", { signal: controller.signal })).rejects.toThrow(
      AbortError,
    );
    expect(post).not.toHaveBeenCalled();
  });
});
