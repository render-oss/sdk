import WebSocket from "ws";

import {
  AbortError,
  RenderError,
  SandboxExecStreamError,
  SandboxSessionUnsupportedError,
} from "../errors.js";
import { getApiError } from "../utils/http.js";
import { getUserAgent } from "../version.js";

const EXEC_SESSION_SUBPROTOCOL = "render.sandbox-exec.v1";

// Binary message stream prefixes.
const STDIN = 0;
const STDOUT = 1;
const STDERR = 2;

const HTTP_SCHEME = /^http/;

// Keep stdin messages below the sandbox's 1 MiB limit.
const MAX_STDIN_CHUNK = 256 * 1024;

/** Signals `SandboxProcess.kill()` can send. They go to the command's whole process group. */
export const SANDBOX_PROCESS_SIGNALS = [
  "SIGHUP",
  "SIGINT",
  "SIGQUIT",
  "SIGKILL",
  "SIGTERM",
  "SIGUSR1",
  "SIGUSR2",
] as const;

export type SandboxProcessSignal = (typeof SANDBOX_PROCESS_SIGNALS)[number];

export type SandboxSpawnOptions = {
  ownerId?: `tea-${string}`;
  /** Aborting kills the command and closes the connection, as `close()` does. */
  signal?: AbortSignal;
  /** Called with each chunk of stdout as it arrives, as raw bytes. */
  onStdout?: (chunk: Uint8Array) => void;
  /** Called with each chunk of stderr as it arrives, as raw bytes. */
  onStderr?: (chunk: Uint8Array) => void;
  /** Collects output for `wait()`. Defaults to `true`. */
  captureOutput?: boolean;
};

export type SandboxProcessResult = {
  exitCode: number;
  /** The signal that ended the command, such as `"SIGTERM"`, when one did. `exitCode` is then -1. */
  signal?: string;
  /** All stdout, decoded as UTF-8. Empty when `captureOutput` is `false`. */
  stdout: string;
  /** All stderr, decoded as UTF-8. Empty when `captureOutput` is `false`. */
  stderr: string;
};

type ServerMessage = {
  type: string;
  execution_id?: string;
  exit_code?: number;
  signal?: string;
  message?: string;
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

/**
 * A command running in a sandbox. `close()` or aborting `spawn()`'s signal kills it.
 * If the connection drops, the command keeps running, its output is lost, and stdin closes
 * after one minute. Use the stop execution endpoint with `id` to stop it.
 */
export class SandboxProcess {
  /** The execution ID, like `exe-…`. Empty if the command was stopped before it started. */
  id = "";

  private stdinClosed = false;
  private done = false;
  private readonly stdout: Buffer[] = [];
  private readonly stderr: Buffer[] = [];
  private readonly started = deferred<void>();
  private readonly result = deferred<SandboxProcessResult>();

  /** @internal Use `SandboxesClient.spawn()`. */
  constructor(
    private readonly ws: WebSocket,
    private readonly options: SandboxSpawnOptions,
  ) {
    ws.binaryType = "nodebuffer";
    ws.on("message", (data: Buffer, isBinary: boolean) => this.onMessage(data, isBinary));
    ws.on("close", () =>
      this.fail(new RenderError("Sandbox process connection closed before the command exited.")),
    );
    ws.on("error", (err) => this.fail(err));

    const onAbort = () => this.abandon(new AbortError());
    options.signal?.addEventListener("abort", onAbort, { once: true });
    const cleanup = () => options.signal?.removeEventListener("abort", onAbort);
    // Handle failures even when wait() is never called.
    void this.result.promise.then(cleanup, cleanup);
  }

  /** @internal Opens a session and waits for the command to start. */
  static async open(params: {
    sandboxId: string;
    uri: string;
    token: string;
    command: string;
    options: SandboxSpawnOptions;
  }): Promise<SandboxProcess> {
    const { sandboxId, uri, token, command, options } = params;
    if (options.signal?.aborted) {
      throw new AbortError();
    }
    const ws = new WebSocket(uri.replace(HTTP_SCHEME, "ws"), EXEC_SESSION_SUBPROTOCOL, {
      headers: { Authorization: `Bearer ${token}`, "User-Agent": getUserAgent() },
    });
    const proc = new SandboxProcess(ws, options);

    ws.on("unexpected-response", (request, response) => {
      const chunks: Buffer[] = [];
      response.on("data", (chunk: Buffer) => chunks.push(chunk));
      response.on("end", () => {
        const status = response.statusCode ?? 0;
        const body = Buffer.concat(chunks).toString("utf8").trim();
        proc.fail(
          status === 501
            ? new SandboxSessionUnsupportedError(sandboxId)
            : getApiError(
                body || response.statusMessage || `status ${status}`,
                new Response(null, { status }),
                "Failed to start sandbox process",
              ),
        );
        request.destroy();
      });
    });
    ws.on("open", () => {
      ws.send(JSON.stringify({ type: "start", command }));
    });

    await proc.started.promise;
    return proc;
  }

  /**
   * Writes to stdin and waits for the data to be written to the connection.
   * Strings are encoded as UTF-8.
   * @throws {RenderError} If stdin or the connection is closed.
   */
  async sendStdin(data: string | Uint8Array): Promise<void> {
    if (this.stdinClosed) {
      throw new RenderError("Stdin is closed.");
    }
    const bytes = typeof data === "string" ? Buffer.from(data, "utf8") : Buffer.from(data);
    for (let offset = 0; offset < bytes.length; offset += MAX_STDIN_CHUNK) {
      const chunk = bytes.subarray(offset, offset + MAX_STDIN_CHUNK);
      await this.send(Buffer.concat([Buffer.of(STDIN), chunk]));
    }
  }

  /**
   * Closes stdin. Repeated calls do nothing.
   * @throws {RenderError} If the connection is closed.
   */
  async closeStdin(): Promise<void> {
    if (this.stdinClosed) {
      return;
    }
    this.stdinClosed = true;
    await this.send(JSON.stringify({ type: "close_stdin" }));
  }

  /**
   * Sends a signal to the command's process group. Defaults to `SIGKILL`.
   * Does nothing after the command exits.
   * @throws {RenderError} If the signal is unsupported or the connection is closed.
   */
  async kill(signal: SandboxProcessSignal = "SIGKILL"): Promise<void> {
    if (!(SANDBOX_PROCESS_SIGNALS as readonly string[]).includes(signal)) {
      throw new RenderError(
        `Unsupported signal ${JSON.stringify(signal)}. Use one of ${SANDBOX_PROCESS_SIGNALS.join(", ")}.`,
      );
    }
    if (this.done) {
      return;
    }
    await this.send(JSON.stringify({ type: "signal", signal }));
  }

  /**
   * Waits for the command to exit, including with a nonzero exit code.
   * @throws {SandboxExecStreamError} If the sandbox couldn't run the command.
   * @throws {RenderError} If the connection closes before the command exits.
   * @throws {AbortError} If `spawn()`'s signal is aborted.
   */
  wait(): Promise<SandboxProcessResult> {
    return this.result.promise;
  }

  /**
   * Kills the command and closes the connection. `wait()` rejects with `RenderError`
   * unless the command has already exited. A dropped connection prevents the kill.
   */
  close(): void {
    this.abandon(new RenderError("Sandbox process was closed."));
  }

  private abandon(err: unknown): void {
    if (!this.done && this.ws.readyState === WebSocket.OPEN) {
      // Send SIGKILL before closing; a disconnected command keeps running.
      this.ws.send(JSON.stringify({ type: "signal", signal: "SIGKILL" }));
    }
    this.fail(err);
    this.ws.close();
  }

  private send(data: Buffer | string): Promise<void> {
    if (this.ws.readyState !== WebSocket.OPEN) {
      return Promise.reject(new RenderError("Sandbox process connection is closed."));
    }
    return new Promise((resolve, reject) => {
      this.ws.send(data, (err) => (err ? reject(err) : resolve()));
    });
  }

  private onMessage(buffer: Buffer, isBinary: boolean): void {
    try {
      if (isBinary) {
        this.onOutput(buffer);
        return;
      }
      const message = JSON.parse(buffer.toString("utf8")) as ServerMessage;
      switch (message.type) {
        case "started":
          this.id = message.execution_id ?? "";
          this.started.resolve();
          return;
        case "exit":
          if (this.done) return;
          this.done = true;
          this.started.resolve();
          this.result.resolve({
            exitCode: message.exit_code ?? -1,
            ...(message.signal ? { signal: message.signal } : {}),
            stdout: Buffer.concat(this.stdout).toString("utf8"),
            stderr: Buffer.concat(this.stderr).toString("utf8"),
          });
          return;
        case "error":
          this.fail(new SandboxExecStreamError(500, message.message ?? "Sandbox command failed."));
          return;
        default:
          // Newer servers may send messages this client doesn't know.
          return;
      }
    } catch (err) {
      this.abandon(err);
    }
  }

  private onOutput(buffer: Buffer): void {
    if (buffer.length < 2) {
      return;
    }
    const chunk = buffer.subarray(1);
    const capture = this.options.captureOutput ?? true;
    if (buffer[0] === STDOUT) {
      if (capture) this.stdout.push(chunk);
      this.options.onStdout?.(chunk);
    } else if (buffer[0] === STDERR) {
      if (capture) this.stderr.push(chunk);
      this.options.onStderr?.(chunk);
    }
  }

  private fail(err: unknown): void {
    if (this.done) return;
    this.done = true;
    this.started.reject(err);
    this.result.reject(err);
  }
}
