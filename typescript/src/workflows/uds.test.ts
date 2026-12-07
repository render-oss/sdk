import http from "node:http";
import { markImportFinished, markSdkStarted } from "../startup.js";
import { UDSClient } from "./uds.js";

vi.mock("node:http");

type RequestCallback = (res: http.IncomingMessage) => void;

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

const INPUT_PARTIAL_RE = /^\/input\?sdk_import_started_at=\d+$/;
const INPUT_FULL_RE =
  /^\/input\?sdk_import_started_at=\d+&sdk_import_finished_at=\d+&sdk_started_at=\d+$/;

// UDSClient request is private, so stub the type for testing.
interface UDSClientRequestable {
  request<T>(path: string, method: string, body?: unknown): Promise<T>;
}

/**
 * Helper to mock http.request with a sequence of responses.
 * Each entry either emits an error or returns an HTTP response.
 */
function mockHttpRequestSequence(
  responses: Array<{ error?: Error; statusCode?: number; body?: string; hang?: boolean }>,
) {
  let callIndex = 0;
  vi.mocked(http.request).mockImplementation(((
    _options: http.RequestOptions,
    callback?: RequestCallback,
  ) => {
    const response = responses[callIndex] ?? responses[responses.length - 1];
    callIndex++;
    let errorHandler: ((err: Error) => void) | undefined;
    const req = {
      on: vi.fn((event: string, handler: any) => {
        if (event === "error") errorHandler = handler;
      }),
      // Only a hanging response lets the idle timeout fire.
      setTimeout: vi.fn((ms: number, onTimeout: () => void) => {
        if (response.hang) setTimeout(onTimeout, ms);
      }),
      destroy: vi.fn((err: Error) => errorHandler?.(err)),
      end: vi.fn(() => {
        if (response.hang) return;
        setImmediate(() => {
          if (response.error) {
            errorHandler?.(response.error);
          } else {
            const res = {
              statusCode: response.statusCode ?? 200,
              [Symbol.asyncIterator]: async function* () {
                yield Buffer.from(response.body ?? "{}");
              },
            } as unknown as http.IncomingMessage;
            callback?.(res);
          }
        });
      }),
    } as unknown as http.ClientRequest;
    return req;
  }) as typeof http.request);
}

describe("UDSClient", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  describe("startup timestamps", () => {
    it("sends captured timestamps on getInput only, omitting missing ones", async () => {
      mockHttpRequestSequence([{ statusCode: 200, body: '{"task_name":"t","input":"W10="}' }]);
      const client = new UDSClient("/tmp/test.sock");
      await client.getInput();
      markImportFinished();
      markSdkStarted();
      await client.getInput();
      await client.sendCallback("result");

      const paths = vi
        .mocked(http.request)
        .mock.calls.map(([options]) => (options as http.RequestOptions).path);
      expect(paths[0]).toMatch(INPUT_PARTIAL_RE);
      expect(paths[1]).toMatch(INPUT_FULL_RE);
      expect(paths[2]).toBe("/callback");
    });
  });

  describe("request (Content-Length via Buffer.byteLength)", () => {
    it("uses byte length for Content-Length when body contains multi-byte UTF-8", async () => {
      const body = { msg: "😀" }; // emoji: 2 code units (JS .length) vs 4 bytes (UTF-8)
      const bodyString = JSON.stringify(body);
      const byteLength = Buffer.byteLength(bodyString);
      const stringLength = bodyString.length;
      expect(byteLength).toBeGreaterThan(stringLength);

      let capturedOptions: http.RequestOptions | undefined;
      let capturedEndArg: string | undefined;
      vi.mocked(http.request).mockImplementation(((
        options: http.RequestOptions,
        callback?: RequestCallback,
      ) => {
        capturedOptions = options;
        const req = {
          on: vi.fn(),
          setTimeout: vi.fn(),
          end: vi.fn((arg?: string) => {
            capturedEndArg = arg;
          }),
        } as unknown as http.ClientRequest;
        setImmediate(() => {
          const res = {
            statusCode: 200,
            [Symbol.asyncIterator]: async function* () {
              yield Buffer.from("{}");
            },
          } as unknown as http.IncomingMessage;
          callback?.(res);
        });
        return req;
      }) as typeof http.request);

      const client = new UDSClient("/tmp/test.sock") as unknown as UDSClientRequestable;
      await client.request("/test", "POST", body);

      const headers = capturedOptions?.headers as Record<string, number> | undefined;
      expect(headers?.["Content-Length"]).toBe(byteLength);
      expect(headers?.["Content-Length"]).not.toBe(stringLength);
      expect(capturedEndArg).toBe(bodyString);
    });

    it("uses Content-Length 0 for GET requests with no body", async () => {
      let capturedOptions: http.RequestOptions | undefined;
      vi.mocked(http.request).mockImplementation(((
        options: http.RequestOptions,
        callback?: RequestCallback,
      ) => {
        capturedOptions = options;
        const req = {
          on: vi.fn(),
          setTimeout: vi.fn(),
          end: vi.fn(),
        } as unknown as http.ClientRequest;
        setImmediate(() => {
          const res = {
            statusCode: 200,
            [Symbol.asyncIterator]: async function* () {
              yield Buffer.from("{}");
            },
          } as unknown as http.IncomingMessage;
          callback?.(res);
        });
        return req;
      }) as typeof http.request);

      const client = new UDSClient("/tmp/test.sock") as unknown as UDSClientRequestable;
      await client.request("/input", "GET");

      const headers = capturedOptions?.headers as Record<string, number> | undefined;
      expect(headers?.["Content-Length"]).toBe(0);
    });
  });

  /** Mocks http.request to always succeed, collecting each request body. */
  function mockHttpRequestCapturingBodies(): string[] {
    const capturedBodies: string[] = [];
    vi.mocked(http.request).mockImplementation(((
      _options: http.RequestOptions,
      callback?: RequestCallback,
    ) => {
      const req = {
        on: vi.fn(),
        setTimeout: vi.fn(),
        end: vi.fn((arg?: string) => {
          if (arg !== undefined) capturedBodies.push(arg);
        }),
      } as unknown as http.ClientRequest;
      setImmediate(() => {
        const res = {
          statusCode: 200,
          [Symbol.asyncIterator]: async function* () {
            yield Buffer.from('{"task_run_id":"trn-1"}');
          },
        } as unknown as http.IncomingMessage;
        callback?.(res);
      });
      return req;
    }) as typeof http.request);
    return capturedBodies;
  }

  describe("runSubtask", () => {
    it("sets idempotency_key and created_at on the request body", async () => {
      const capturedBodies = mockHttpRequestCapturingBodies();

      const client = new UDSClient("/tmp/test.sock");
      const taskRunId = await client.runSubtask("my-task", ["arg"]);
      expect(taskRunId).toBe("trn-1");

      const body = JSON.parse(capturedBodies[0] ?? "{}");
      expect(body.idempotency_key).toMatch(UUID_V4);
      expect(typeof body.created_at).toBe("string");
      // created_at must be a valid timestamp.
      expect(Number.isNaN(Date.parse(body.created_at))).toBe(false);
    });

    it("generates a distinct idempotency_key per call", async () => {
      const capturedBodies = mockHttpRequestCapturingBodies();

      const client = new UDSClient("/tmp/test.sock");
      await client.runSubtask("my-task", ["arg"]);
      await client.runSubtask("my-task", ["arg"]);

      const keys = capturedBodies.map((body) => JSON.parse(body).idempotency_key);
      expect(keys).toHaveLength(2);
      expect(keys[0]).toMatch(UUID_V4);
      expect(keys[1]).toMatch(UUID_V4);
      expect(keys[0]).not.toBe(keys[1]);
    });

    it("sends no step_key from a plain task", async () => {
      const capturedBodies = mockHttpRequestCapturingBodies();

      const client = new UDSClient("/tmp/test.sock");
      await client.runSubtask("my-task", ["arg"]);

      expect(JSON.parse(capturedBodies[0] ?? "{}")).not.toHaveProperty("step_key");
    });
  });

  describe("runFlowSubtask", () => {
    it.each([
      { name: "no sub key", step: { seq: 3 } },
      { name: "a sub key", step: { seq: 3, sub_key: "child" } },
    ])("sends the step_key and no idempotency_key with $name", async ({ step }) => {
      const capturedBodies = mockHttpRequestCapturingBodies();

      const client = new UDSClient("/tmp/test.sock");
      const taskRunId = await client.runFlowSubtask("my-task", ["arg"], step);
      expect(taskRunId).toBe("trn-1");

      const body = JSON.parse(capturedBodies[0] ?? "{}");
      expect(body).not.toHaveProperty("idempotency_key");
      expect(body.step_key).toEqual(step);
      expect(body.task_name).toBe("my-task");
      expect(Number.isNaN(Date.parse(body.created_at))).toBe(false);
    });
  });

  describe("retry on transient errors", () => {
    beforeEach(() => {
      vi.useFakeTimers();
    });

    afterEach(() => {
      vi.useRealTimers();
    });

    it("retries on connection error then succeeds", async () => {
      mockHttpRequestSequence([
        { error: new Error("connect ECONNREFUSED /render/render.sock") },
        { error: new Error("connect ENOENT /render/render.sock") },
        { statusCode: 200, body: '{"task_name":"test","input":"W10="}' },
      ]);

      const client = new UDSClient("/tmp/test.sock");
      const promise = client.getInput();
      await vi.runAllTimersAsync();
      const result = await promise;

      expect(result.task_name).toBe("test");
      expect(http.request).toHaveBeenCalledTimes(3);
    });

    it("retries on 5xx then succeeds", async () => {
      mockHttpRequestSequence([
        { statusCode: 500, body: "internal server error" },
        { statusCode: 200, body: "{}" },
      ]);

      const client = new UDSClient("/tmp/test.sock");
      const promise = client.sendCallback("result");
      await vi.runAllTimersAsync();
      await promise;

      expect(http.request).toHaveBeenCalledTimes(2);
    });

    it("retries on 429 then succeeds", async () => {
      mockHttpRequestSequence([
        { statusCode: 429, body: "rate limited" },
        { statusCode: 200, body: "{}" },
      ]);

      const client = new UDSClient("/tmp/test.sock");
      const promise = client.sendCallback("result");
      await vi.runAllTimersAsync();
      await promise;

      expect(http.request).toHaveBeenCalledTimes(2);
    });

    it("does not retry on 4xx client error", async () => {
      mockHttpRequestSequence([{ statusCode: 400, body: "bad request" }]);

      const client = new UDSClient("/tmp/test.sock");
      const promise = client.sendCallback("result");
      // Attach rejection handler before advancing timers to avoid unhandled rejection warnings
      const assertion = expect(promise).rejects.toThrow("HTTP 400: bad request");
      await vi.runAllTimersAsync();

      await assertion;
      expect(http.request).toHaveBeenCalledTimes(1);
    });

    it("throws after exhausting all retries", async () => {
      mockHttpRequestSequence([{ error: new Error("connect ECONNREFUSED /render/render.sock") }]);

      const client = new UDSClient("/tmp/test.sock");
      const promise = client.sendCallback("result");
      const assertion = expect(promise).rejects.toThrow("ECONNREFUSED");
      await vi.runAllTimersAsync();

      await assertion;
      expect(http.request).toHaveBeenCalledTimes(25);
    });

    it.each([
      ["stepSleep", (c: UDSClient) => c.stepSleep({ step_key: { seq: 0 }, duration_ms: 1000 })],
    ])("%s gives up after the same retry limit on 503s", async (_name, call) => {
      mockHttpRequestSequence([{ statusCode: 503, body: "paused" }]);

      const promise = call(new UDSClient("/tmp/test.sock"));
      const assertion = expect(promise).rejects.toThrow("HTTP 503: paused");
      await vi.runAllTimersAsync();

      await assertion;
      expect(http.request).toHaveBeenCalledTimes(25);
    });

    // Every call renderd answers without holding gets the default timeout.
    // The client never reads the step bodies, so empty ones are enough.
    const quickCalls: Array<[string, string, (c: UDSClient) => Promise<unknown>]> = [
      ["getInput", "/input", (c) => c.getInput()],
      ["sendCallback", "/callback", (c) => c.sendCallback("result")],
      ["runSubtask", "/run-subtask", (c) => c.runSubtask("t", [])],
      ["runFlowSubtask", "/run-subtask", (c) => c.runFlowSubtask("t", [], { seq: 0 })],
      ["wait", "/wait", (c) => c.wait({ targets: [] })],
      ["stepSleep", "/step-sleep", (c) => c.stepSleep({ step_key: { seq: 0 }, duration_ms: 1000 })],
      ["getSubtaskResult", "/get-subtask-result", (c) => c.getSubtaskResult("trn-1")],
      ["stepStart", "/step-inline/start", (c) => c.stepStart({} as never)],
      ["stepAttempt", "/step-inline/attempt", (c) => c.stepAttempt({} as never)],
      ["stepComplete", "/step-inline/complete", (c) => c.stepComplete({} as never)],
      ["registerTasks", "/register-tasks", (c) => c.registerTasks([])],
    ];

    it.each(quickCalls)(
      "%s times out a hung request after 60s and retries",
      async (_n, _p, call) => {
        mockHttpRequestSequence([{ hang: true }, { body: '{"task_run_id":"trn-1"}' }]);

        const promise = call(new UDSClient("/tmp/test.sock"));
        await vi.advanceTimersByTimeAsync(59_999);
        expect(http.request).toHaveBeenCalledTimes(1);
        await vi.runAllTimersAsync();

        await promise;
        expect(http.request).toHaveBeenCalledTimes(2);
      },
    );

    it.each(quickCalls)(
      "%s gives up after the retry limit when every request hangs",
      async (_n, path, call) => {
        mockHttpRequestSequence([{ hang: true }]);

        const promise = call(new UDSClient("/tmp/test.sock"));
        const assertion = expect(promise).rejects.toThrow(`Request to ${path}`);
        await vi.runAllTimersAsync();

        await assertion;
        await expect(promise).rejects.toThrow("timed out after 60000ms");
        expect(http.request).toHaveBeenCalledTimes(25);
      },
    );
  });
});
