import { mkdtempSync, rmSync } from "node:fs";
import http from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { runInNewContext } from "node:vm";
import { canonicalJson, decodeArgs, decodeOutput } from "../encoding.js";
import { TaskExecutor, UnreportedError } from "../executor.js";
import { flow } from "../flow.js";
import { TaskRegistry } from "../registry.js";
import { task } from "../task.js";
import type {
  CallbackRequest,
  FlowContext,
  RegisterTaskOptions,
  SleepDuration,
  StepAttemptRecord,
  StepAttemptRequest,
  StepCompleteRequest,
  StepRecord,
  StepStartRequest,
  WaitResponse,
  WaitTargetsRequest,
  WaitTargetsResponse,
} from "../types.js";
import { UDSClient } from "../uds.js";
import { requireZstd, zstd } from "../zstd.js";
import { parseDuration, toDurationMs } from "./duration.js";
import { FlowFailedError, StepError } from "./errors.js";

// Loads the real codec unless a test makes this runtime lack zstd.
vi.mock("../zstd.js", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../zstd.js")>();
  return { ...actual, requireZstd: vi.fn(actual.requireZstd) };
});

/**
 * Checks a step payload as renderd does: a json_zstd payload is one frame
 * that declares its content size, and a size given must match the value.
 */
function checkPayload(data: string | undefined, serializer = 1, size?: number): void {
  if (data === undefined) return;
  const bytes = Buffer.from(data, "base64");
  let length = bytes.length;
  if (serializer === 2) {
    const descriptor = bytes[4] ?? 0;
    if (descriptor >> 6 === 0 && (descriptor & 0x20) === 0) {
      throw new Error("json_zstd frame doesn't declare its content size");
    }
    length = zstd().decompress(bytes).length;
  }
  if (size !== undefined && size !== length) {
    throw new Error(`payload size ${size} doesn't match its ${length} bytes`);
  }
}

/** Answers 200 with no body, as renderd's /step-sleep does. */
const EMPTY_BODY = Symbol("empty body");

const b64 = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64");
const unb64 = (value: string) => JSON.parse(Buffer.from(value, "base64").toString());

/** json_zstd frames written by the Python SDK, by the JSON they hold. */
const PYTHON_ZSTD = {
  '["a"]': "KLUv/SAFKQAAWyJhIl0=",
  '["recorded"]': "KLUv/SAMYQAAWyJyZWNvcmRlZCJd",
  '["ch_123"]': "KLUv/SAKUQAAWyJjaF8xMjMiXQ==",
  '["winner"]': "KLUv/SAKUQAAWyJ3aW5uZXIiXQ==",
};

/** Stands in for a Temporal.Duration, which Node doesn't ship natively yet. */
const temporalDuration = (totalMs: number | Error, iso = "PT1H30M") => ({
  [Symbol.toStringTag]: "Temporal.Duration",
  total: () => {
    if (totalMs instanceof Error) throw totalMs;
    return totalMs;
  },
  toString: () => iso,
});

const RETRY_NOT_ALLOWED_RE = /retry policy is not allowed on a workflow/;
const NO_BATCH_RE = /Step 0 completed without a recorded completion batch/;
const WITHIN_STEP_RE = /ctx\.step can't be called within a step: step "nested"/;
const NAME_FIRST_RE = /takes the step's name first/;
const EMPTY_NAME_RE = /needs a non-empty step name/;
const UNREGISTERED_WORKFLOW_RE = /Workflow 'gone' is not registered/;
const USE_STEP_RE = /use ctx\.step to run a function/;
const USE_INVOKE_RE = /is a registered task; use ctx\.invoke to run it/;
const USE_INVOKE_FOR_WORKFLOW_RE =
  /child is a workflow; use ctx\.invoke to run it as a child workflow/;
const SLEEP_LIMIT_RE = /at most 30 days/;
const SLEEP_MINIMUM_RE = /at least 5 seconds/;
const SIGNAL_CHANNEL_RE = /needs a channelName of 1 to 128/;
const INVALID_DURATION_RE = /Invalid duration/;
const WHOLE_MS_RE = /whole, non-negative number of milliseconds/;
const CALENDAR_UNITS_RE = /Invalid duration P1M: .* not weeks, months or years/;
const NEGATIVE_RE = /Invalid duration -PT1S: it can't be negative/;
const DURATION_KINDS_RE = /a number of milliseconds, or a Temporal\.Duration/;
const HTTP_422_RE = /HTTP 422/;
const HTTP_409_RE = /Workflow step was rejected: HTTP 409/;
const CIRCULAR_ENCODING_RE = /circular|cyclic/i;

type InlineKind = "start" | "attempt" | "complete";

interface InlineRequests {
  start: StepStartRequest;
  attempt: StepAttemptRequest;
  complete: StepCompleteRequest;
}

interface Injected {
  status: number;
  body: unknown;
  remaining?: number;
}

/**
 * A stand-in for renderd and the Step History Service, speaking the socket
 * protocol over a real Unix socket. Step writes are first-writer-wins, and
 * each execution sees the history recorded so far, so running the executor
 * again is a replay.
 */
class FakeDurableServer {
  attempt = 0;
  readonly steps = new Map<number, StepRecord>();
  readonly stepAttempts: StepAttemptRecord[] = [];
  readonly callbacks: CallbackRequest[] = [];
  readonly requests: { path: string; body: any }[] = [];
  /** Whether /wait finds open sleeps due. */
  sleepsDue = true;
  /** Signals sent through the REST API, by name, as the output the API stores for them. */
  readonly signals = new Map<string, string | undefined>();
  wait: (childRunId: string) => WaitResponse = () => ({
    action: "done",
    complete: { output: b64(["child result"]) },
  });
  /** Answer the next request(s) to a path with this status instead. */
  readonly inject = new Map<string, Injected>();
  /** Runs before a /step-inline/<kind> request is applied. */
  beforeInline?: (kind: InlineKind, body: any) => void;
  /** Lineage /input reports, as the server sends it for a child run. */
  lineage: { root_task_run_id?: string; parent_task_run_id?: string } = {};

  readonly socketPath: string;
  private readonly dir: string;
  private readonly server: http.Server;

  constructor(
    private readonly taskName: string,
    private readonly args: unknown[] = [],
  ) {
    this.dir = mkdtempSync(join(tmpdir(), "rnd-"));
    this.socketPath = join(this.dir, "s.sock");
    this.server = http.createServer((req, res) => this.handle(req, res));
  }

  start(): Promise<void> {
    return new Promise((resolve) => this.server.listen(this.socketPath, resolve));
  }

  async stop(): Promise<void> {
    await new Promise((resolve) => this.server.close(resolve));
    rmSync(this.dir, { recursive: true, force: true });
  }

  /** Run one workflow attempt. Each call after the first is a replay. */
  async execute(): Promise<{ outcome?: string; error?: unknown }> {
    try {
      const outcome = await new TaskExecutor(this.socketPath).executeTask();
      return { outcome };
    } catch (error) {
      return { error };
    } finally {
      this.attempt++;
    }
  }

  paths(): string[] {
    return this.requests.map((r) => r.path);
  }

  inline<K extends InlineKind>(kind: K): InlineRequests[K][] {
    return this.requests.filter((r) => r.path === `/step-inline/${kind}`).map((r) => r.body);
  }

  lastCallback(): CallbackRequest {
    const callback = this.callbacks.at(-1);
    if (!callback) {
      throw new Error("no callback");
    }
    return callback;
  }

  output(): unknown {
    const output = this.lastCallback().complete?.output;
    if (output === undefined) {
      throw new Error(`no completed callback: ${JSON.stringify(this.lastCallback())}`);
    }
    return output === "" ? undefined : unb64(output)[0];
  }

  private handle(req: http.IncomingMessage, res: http.ServerResponse): void {
    const chunks: Buffer[] = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => {
      // Route on the path alone; GET /input carries startup timestamps as a query.
      const path = (req.url ?? "").split("?")[0];
      const raw = Buffer.concat(chunks).toString();
      const body = raw ? JSON.parse(raw) : undefined;
      this.requests.push({ path, body });

      const injected = this.inject.get(path);
      if (injected) {
        injected.remaining = (injected.remaining ?? 1) - 1;
        if (injected.remaining === 0) this.inject.delete(path);
        res.statusCode = injected.status;
        res.end(JSON.stringify(injected.body));
        return;
      }

      let answer: unknown;
      try {
        answer = this.respond(path, body);
      } catch (error) {
        res.statusCode = 400;
        res.end(JSON.stringify({ message: String(error) }));
        return;
      }
      if (answer === EMPTY_BODY) {
        res.end();
        return;
      }
      res.setHeader("Content-Type", "application/json");
      res.end(JSON.stringify(answer ?? null));
    });
  }

  private respond(path: string, body: any): unknown {
    const now = new Date().toISOString();
    switch (path) {
      case "/input":
        return {
          task_name: this.taskName,
          input: b64(this.args),
          task_run_id: "trn-wf",
          ...this.lineage,
          is_workflow: true,
          attempt: this.attempt,
          history:
            this.attempt === 0
              ? {}
              : {
                  steps: [...this.steps.values()].sort((a, b) => a.step_key.seq - b.step_key.seq),
                  step_attempts: this.stepAttempts,
                },
        };
      case "/callback":
        this.callbacks.push(body);
        return undefined;
      case "/step-inline/start":
        this.beforeInline?.("start", body);
        return this.stepStart(body, now);
      case "/step-inline/attempt":
        this.beforeInline?.("attempt", body);
        return this.stepAttempt(body, now);
      case "/step-inline/complete":
        this.beforeInline?.("complete", body);
        return this.stepComplete(body);
      case "/run-subtask": {
        const childRunId = `child-${body.step_key.seq}`;
        this.record({
          ...this.base(body, now),
          type: "invoked",
          task_name: body.task_name,
          input: body.input,
          child_run_id: childRunId,
        });
        return { task_run_id: childRunId };
      }
      case "/step-sleep": {
        this.record({ ...this.base(body, now), type: "sleep", input: b64(body.duration_ms) });
        return EMPTY_BODY;
      }
      case "/step-signal": {
        this.record({
          ...this.base(body, now),
          type: "signal",
          signal_channel: body.signal_channel,
        });
        return EMPTY_BODY;
      }
      case "/wait":
        return this.waitOn(body, now);
      default:
        return undefined;
    }
  }

  /**
   * Like the server: an awaited step that's already complete answers with its
   * recorded outcome, an open invoked step completes when its task finishes
   * (`wait`), an open sleep completes once `sleepsDue` is set, and an open
   * signal completes once `signals` has its name. Any other
   * open step is a 400.
   */
  private waitOn(body: WaitTargetsRequest, now: string): WaitTargetsResponse {
    const results = body.targets.map(({ step_key }) => {
      const row = this.steps.get(step_key.seq);
      if (!row) {
        throw new Error(`wait on step ${step_key.seq}, which isn't recorded`);
      }
      const complete = () => {
        row.completed_at = now;
        row.workflow_attempt = this.attempt;
        row.completion_batch = body.completion_batch;
      };
      if (!row.completed_at && row.type === "sleep") {
        if (this.sleepsDue) {
          complete();
        }
      } else if (!row.completed_at && row.type === "signal") {
        const name = row.signal_channel ?? "";
        if (this.signals.has(name)) {
          row.output = this.signals.get(name);
          complete();
        }
      } else if (!row.completed_at) {
        if (row.type !== "invoked") {
          throw new Error(`open ${row.type} step ${step_key.seq} can't be waited on`);
        }
        const answer = this.wait(row.child_run_id ?? "");
        if (answer.action === "done") {
          if (answer.complete) row.output = answer.complete.output;
          if (answer.error) row.error = { name: "TaskError", message: answer.error.details };
          complete();
        }
      }
      return row.completed_at
        ? {
            step_key,
            resolved: true,
            result: {
              output: row.output,
              output_serializer: row.output_serializer,
              error: row.error,
            },
          }
        : { step_key, resolved: false };
    });
    return {
      action: results.some((r) => r.resolved) ? "proceed" : "suspending",
      results,
    };
  }

  private base(body: any, now: string) {
    return {
      step_key: body.step_key,
      // Set by the completion, not the start.
      workflow_attempt: 0,
      started_at: now,
    };
  }

  private record(row: StepRecord): void {
    if (!this.steps.has(row.step_key.seq)) {
      this.steps.set(row.step_key.seq, row);
    }
  }

  private stepStart(body: StepStartRequest, now: string): unknown {
    const row = this.steps.get(body.step_key.seq);
    if (row) {
      return { applied: false, step: row };
    }
    checkPayload(body.input, body.input_serializer, body.input_size);
    this.record({
      ...this.base(body, now),
      type: "inline",
      task_name: body.task_name,
      input: body.input,
      input_serializer: body.input_serializer,
    });
    return { applied: true };
  }

  private stepAttempt(body: StepAttemptRequest, now: string): unknown {
    const exists = this.stepAttempts.some(
      (a) => a.step_key.seq === body.step_key.seq && a.attempt === body.attempt,
    );
    if (!exists) {
      this.stepAttempts.push({
        step_key: body.step_key,
        attempt: body.attempt,
        workflow_attempt: this.attempt,
        error: body.error,
        started_at: body.started_at,
        ended_at: now,
      });
    }
    return { applied: !exists };
  }

  /** Mirrors renderd's checks on a completion, then records it first-writer-wins. */
  private stepComplete(body: StepCompleteRequest): unknown {
    const { key, outcome } = body;
    const final = outcome.final_attempt;
    if (body.session_id !== "trn-wf" || !outcome.completed_at) {
      throw new Error(
        `complete needs the run's session_id and completed_at: ${JSON.stringify(body)}`,
      );
    }
    if (outcome.output && final) {
      throw new Error("complete has both an output and a final attempt");
    }
    if (
      final &&
      (final.session_id !== body.session_id ||
        final.key.seq !== key.seq ||
        final.ended_at !== outcome.completed_at)
    ) {
      throw new Error(`final attempt doesn't match its completion: ${JSON.stringify(body)}`);
    }
    const row = this.steps.get(key.seq);
    if (!row) {
      throw new Error(`complete with no start row for seq ${key.seq}`);
    }
    if (row.completed_at) {
      return {
        applied: false,
        outcome: { output: row.output, output_serializer: row.output_serializer, error: row.error },
      };
    }
    if (final) {
      const error = unb64(final.error.data ?? "");
      const attempt: StepAttemptRecord = {
        step_key: key,
        attempt: final.attempt,
        // Like renderd: every write carries the session's workflow attempt.
        workflow_attempt: this.attempt,
        error,
        started_at: final.started_at,
        ended_at: final.ended_at,
      };
      // Like the Step History Service: a final attempt may reuse a recorded
      // attempt number only if it is the same attempt.
      const recorded = this.stepAttempts.find(
        (a) => a.step_key.seq === key.seq && a.attempt === final.attempt,
      );
      if (recorded && canonicalJson(recorded) !== canonicalJson({ ...recorded, ...attempt })) {
        throw new Error(`final attempt ${final.attempt} differs from the recorded one`);
      }
      if (!recorded) this.stepAttempts.push(attempt);
      row.error = error;
    }
    row.workflow_attempt = this.attempt;
    row.completed_at = outcome.completed_at;
    row.completion_batch = body.completion_batch;
    if (outcome.output?.data !== undefined) {
      checkPayload(outcome.output.data, outcome.output.serializer, outcome.output.size);
      row.output = outcome.output.data;
      row.output_serializer = outcome.output.serializer;
    }
    return { applied: true };
  }
}

describe("workflow", () => {
  let server: FakeDurableServer;

  beforeEach(() => {
    TaskRegistry.getInstance().clear();
  });

  afterEach(async () => {
    vi.restoreAllMocks();
    await server?.stop();
  });

  /** The step keys each /wait was blocked on. */
  const waits = () =>
    server.requests
      .filter((r) => r.path === "/wait")
      .map((r) => r.body.targets.map((t: { step_key: unknown }) => t.step_key));

  async function serve(name: string, args: unknown[] = []): Promise<FakeDurableServer> {
    server = new FakeDurableServer(name, args);
    await server.start();
    return server;
  }

  describe("registration", () => {
    it("rejects a retry policy from an untyped caller", () => {
      const options: any = { name: "wf", retry: { maxRetries: 1, waitDurationMs: 0 } };
      expect(() => flow(options, () => 1)).toThrow(RETRY_NOT_ALLOWED_RE);
      expect(TaskRegistry.getInstance().has("wf")).toBe(false);
    });

    it("marks workflows when registering", async () => {
      task({ name: "plain" }, () => 1);
      flow({ name: "wf", plan: "starter" }, () => 1);
      await serve("unused");

      await new TaskExecutor(server.socketPath).registerTasks();

      expect(server.requests).toEqual([
        {
          path: "/register-tasks",
          body: {
            tasks: [
              { name: "plain" },
              { name: "wf", options: { plan: "starter" }, workflow: true },
            ],
          },
        },
      ]);
    });

    it("lets a later registration replace one of the other kind", () => {
      const registry = TaskRegistry.getInstance();
      task({ name: "shared" }, () => 1);
      flow({ name: "shared" }, () => 1);
      expect(registry.has("shared")).toBe(false);
      expect(registry.getFlow("shared")?.name).toBe("shared");

      task({ name: "shared" }, () => 1);
      expect(registry.has("shared")).toBe(true);
      expect(registry.getFlow("shared")).toBeUndefined();
    });
  });

  describe("inline steps", () => {
    it("records each step and memoizes it on replay", async () => {
      let calls = 0;
      function double(n: number) {
        calls++;
        return n * 2;
      }
      flow({ name: "wf" }, async (ctx, n: number) => {
        const a = await ctx.step("double", double, [n]);
        const b = await ctx.step("plusOne", () => a + 1);
        return [a, b, ctx.metadata];
      });
      await serve("wf", [5]);

      expect(await server.execute()).toEqual({ outcome: "completed" });
      expect(server.output()).toEqual([10, 11, { flowRunId: "trn-wf", rootFlowRunId: "trn-wf" }]);
      expect(
        server.inline("start").map((s) => [s.step_key, s.task_name, unb64(s.input ?? "")]),
      ).toEqual([
        [{ seq: 0 }, "double", [5]],
        [{ seq: 1 }, "plusOne", []],
      ]);
      expect(
        server
          .inline("complete")
          .map((c) => [
            c.session_id,
            c.key,
            c.outcome.output?.serializer,
            unb64(c.outcome.output?.data ?? ""),
          ]),
      ).toEqual([
        ["trn-wf", { seq: 0 }, 1, [10]],
        ["trn-wf", { seq: 1 }, 1, [11]],
      ]);

      server.requests.length = 0;
      await server.execute();
      expect(calls).toBe(1);
      expect(server.output()).toEqual([10, 11, { flowRunId: "trn-wf", rootFlowRunId: "trn-wf" }]);
      expect(server.paths()).toEqual(["/input", "/callback"]);
    });

    it("compresses a step input and output of 1 KiB or more, and replays them", async () => {
      const big = "x".repeat(2000);
      const echo = vi.fn((value: string) => value);
      flow({ name: "wf" }, (ctx) => ctx.step("echo", echo, [big]));
      await serve("wf");
      const size = Buffer.byteLength(JSON.stringify([big]));

      await server.execute();
      expect(server.output()).toBe(big);
      const [start] = server.inline("start");
      expect([start?.input_serializer, start?.input_size]).toEqual([2, size]);
      expect(decodeArgs(start?.input, start?.input_serializer)).toEqual([big]);
      const output = server.inline("complete")[0]?.outcome.output;
      expect([output?.serializer, output?.size]).toEqual([2, size]);
      expect(decodeOutput(output?.data, output?.serializer)).toBe(big);

      await server.execute();
      expect(server.output()).toBe(big);
      expect(echo).toHaveBeenCalledTimes(1);
    });

    it("keeps a step input and output under 1 KiB as JSON, with their size", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("echo", (value: string) => value, ["small"]));
      await serve("wf");
      await server.execute();
      const [start] = server.inline("start");
      expect([start?.input_serializer, start?.input_size]).toEqual([1, 9]);
      expect(server.inline("complete")[0]?.outcome.output).toEqual({
        serializer: 1,
        data: b64(["small"]),
        size: 9,
      });
    });

    it("keeps a large step error as JSON", async () => {
      flow({ name: "wf" }, (ctx) =>
        ctx.step("fail", () => {
          throw new Error("x".repeat(2000));
        }),
      );
      await serve("wf");
      await server.execute();
      const error = server.inline("complete")[0]?.outcome.final_attempt?.error;
      expect(error?.serializer).toBe(1);
      expect(error?.size).toBeUndefined();
      expect(unb64(error?.data ?? "")).toMatchObject({ message: "x".repeat(2000) });
    });

    it("returns what a replay would, not the live value", async () => {
      flow({ name: "wf" }, async (ctx) => {
        const value = await ctx.step("obj", () => ({ n: 1, skip: undefined }));
        return value;
      });
      await serve("wf");
      await server.execute();
      expect(server.output()).toEqual({ n: 1 });
    });

    it("accepts a plain object from another realm", async () => {
      flow({ name: "wf" }, async (ctx) => ctx.step("obj", () => runInNewContext("({ n: 1 })")));
      await serve("wf");
      await server.execute();
      expect(server.output()).toEqual({ n: 1 });
    });

    it("accepts an undefined step result and replays it", async () => {
      let calls = 0;
      flow({ name: "wf" }, async (ctx) => {
        const value = await ctx.step("void", () => {
          calls++;
        });
        return value === undefined;
      });
      await serve("wf");
      await server.execute();
      expect(server.output()).toBe(true);
      await server.execute();
      expect(server.output()).toBe(true);
      expect(calls).toBe(1);
    });

    it.each([
      ["a BigInt", 1n, "BigInt"],
      ["NaN", Number.NaN, "NaN"],
      ["a Date", new Date(0), "Date"],
      ["a class instance", new (class Order {})(), "Order"],
      ["a nested Date", { at: [new Date(0)] }, "Date"],
      ["a function", () => 1, "function"],
      ["a function property", { cb: () => 1 }, "function"],
      ["a function in an array", [() => 1], "function"],
      ["a symbol", Symbol("value"), "symbol"],
      ["a symbol property", { value: Symbol("value") }, "symbol"],
      ["a symbol in an array", [Symbol("value")], "symbol"],
      ["undefined in an array", [undefined, 1], "undefined"],
      ["undefined in a nested array", { values: [undefined, 1] }, "undefined"],
      ["a sparse array", new Array(1), "undefined"],
    ])("fails a step that returns %s without retrying it", async (_, result, message) => {
      let calls = 0;
      function step() {
        calls++;
        return result;
      }
      flow({ name: "wf" }, async (ctx) => {
        try {
          await ctx.step("step", step, [], { retry: { maxRetries: 2, waitDurationMs: 0 } });
        } catch (e) {
          return [(e as StepError).errorName, (e as StepError).message];
        }
      });
      await serve("wf");
      await server.execute();
      expect(calls).toBe(1);
      expect(server.inline("attempt")).toHaveLength(0);
      expect(server.output()).toEqual(["TypeError", expect.stringContaining(message)]);
    });

    describe.each([false, true])("argument encoding with replay=%s", (replay) => {
      it.each([
        { kind: "BigInt", value: () => 1n, cause: "BigInt" },
        {
          kind: "circular",
          value: () => {
            const value: unknown[] = [];
            value.push(value);
            return value;
          },
          cause: CIRCULAR_ENCODING_RE,
        },
      ])("fails the workflow for $kind arguments even if caught", async ({ value, cause }) => {
        const fn = vi.fn((arg: unknown) => arg);
        flow({ name: "wf" }, async (ctx) => {
          try {
            return await ctx.step("encode-args", fn, [value()], {
              retry: { maxRetries: 2, waitDurationMs: 0 },
            });
          } catch {
            return "swallowed";
          }
        });
        await serve("wf");
        if (replay) {
          server.attempt = 1;
          server.steps.set(0, {
            step_key: { seq: 0 },
            type: "inline",
            task_name: "encode-args",
            workflow_attempt: 0,
            input: b64([1]),
            output: b64([1]),
            started_at: new Date().toISOString(),
            completed_at: new Date().toISOString(),
          });
        }

        const { error } = await server.execute();
        expect(error).toBeInstanceOf(FlowFailedError);
        expect(server.lastCallback().error?.details).toContain('Arguments for step "encode-args"');
        expect(server.lastCallback().error?.details).toMatch(cause);
        expect(server.lastCallback().complete).toBeUndefined();
        expect(fn).not.toHaveBeenCalled();
        expect(server.inline("start")).toEqual([]);
        expect(server.inline("attempt")).toEqual([]);
        expect(server.inline("complete")).toEqual([]);
      });
    });

    it("gives the step a copy of its arguments", async () => {
      flow({ name: "wf" }, async (ctx) => {
        const order = { items: [1] };
        await ctx.step("mutate", (o: { items: number[] }) => o.items.push(2), [order]);
        return order;
      });
      await serve("wf");
      await server.execute();
      expect(server.output()).toEqual({ items: [1] });
    });

    it("retries in-process and records each failed attempt", async () => {
      let calls = 0;
      function flaky() {
        calls++;
        if (calls < 3) throw new Error(`fail ${calls}`);
        return "ok";
      }
      flow({ name: "wf" }, (ctx) =>
        ctx.step("flaky", flaky, [], { retry: { maxRetries: 3, waitDurationMs: 0 } }),
      );
      await serve("wf");
      await server.execute();

      expect(server.output()).toBe("ok");
      expect(server.inline("attempt").map((a) => [a.attempt, a.error?.message])).toEqual([
        [0, "fail 1"],
        [1, "fail 2"],
      ]);
      expect(server.inline("complete")).toHaveLength(1);
    });

    it("sends when each retry is due and waits until then", async () => {
      const now = Date.parse("2026-01-02T03:04:05.000Z");
      vi.spyOn(Date, "now").mockReturnValue(now);
      const waits: number[] = [];
      const setTimeout = globalThis.setTimeout;
      vi.spyOn(globalThis, "setTimeout").mockImplementation((callback, ms, ...args) => {
        waits.push(ms ?? 0);
        // Skip the retry waits, but not the client's request timeout.
        return setTimeout(callback, ms === 100 || ms === 200 ? 0 : ms, ...args);
      });
      function failing(): never {
        throw new Error("down");
      }
      flow({ name: "wf" }, (ctx) =>
        ctx.step("failing", failing, [], {
          retry: { maxRetries: 2, waitDurationMs: 100, backoffScaling: 2 },
        }),
      );
      await serve("wf");
      await server.execute();

      expect(server.inline("attempt").map((a) => [a.attempt, a.retry_at])).toEqual([
        [0, "2026-01-02T03:04:05.100Z"],
        [1, "2026-01-02T03:04:05.200Z"],
      ]);
      expect(waits).toEqual(expect.arrayContaining([100, 200]));
      // The final attempt completes the step instead, with no retry to schedule.
      expect(server.inline("complete")).toHaveLength(1);
      expect(server.inline("complete")[0]?.outcome.final_attempt?.attempt).toBe(2);
    });

    it.each([0, 1])(
      "names the failed step and final error after %s retries and replay",
      async (maxRetries) => {
        const message = "Card ending 4242 was declined by the issuer";
        const charge = vi.fn(() => {
          const error = new Error(
            charge.mock.calls.length > maxRetries ? message : "temporary failure",
          );
          error.name =
            charge.mock.calls.length > maxRetries ? "PaymentDeclinedError" : "TemporaryError";
          throw error;
        });
        flow({ name: "wf" }, (ctx) =>
          ctx.step("charge_card", charge, [], { retry: { maxRetries, waitDurationMs: 0 } }),
        );
        await serve("wf");

        for (let execution = 0; execution < 2; execution++) {
          const result = await server.execute();
          expect(result.error).toBeInstanceOf(StepError);
          expect(result.error).toMatchObject({
            name: "StepError",
            errorName: "PaymentDeclinedError",
            stepName: "charge_card",
            originalMessage: message,
          });
          expect(server.lastCallback().error?.details).toBe(
            `Step 'charge_card' failed with PaymentDeclinedError: ${message}`,
          );
          expect(charge).toHaveBeenCalledTimes(maxRetries + 1);
          expect(server.inline("start")).toHaveLength(1);
          expect(server.inline("attempt")).toHaveLength(maxRetries);
          expect(server.inline("complete")).toHaveLength(1);
          expect(server.steps.get(0)?.error).toMatchObject({
            name: "PaymentDeclinedError",
            message,
          });
        }
      },
    );

    it.each(["start", "complete"])("names a competing failure adopted at %s", async (boundary) => {
      const work = vi.fn(() => "local result");
      flow({ name: "wf" }, (ctx) => ctx.step("charge_card", work));
      await serve("wf");
      server.beforeInline = (kind) => {
        if (kind !== boundary) return;
        server.steps.set(0, {
          step_key: { seq: 0 },
          type: "inline",
          task_name: "charge_card",
          workflow_attempt: 0,
          input: b64([]),
          started_at: new Date().toISOString(),
          completed_at: new Date().toISOString(),
          completion_batch: 1,
          error: { name: "PaymentDeclinedError", message: "declined by another attempt" },
        });
      };

      for (let execution = 0; execution < 2; execution++) {
        const result = await server.execute();
        expect(result.error).toBeInstanceOf(StepError);
        expect(server.lastCallback().error?.details).toBe(
          "Step 'charge_card' failed with PaymentDeclinedError: declined by another attempt",
        );
        expect(work).toHaveBeenCalledTimes(boundary === "start" ? 0 : 1);
        expect(server.inline("start")).toHaveLength(1);
      }
    });

    it.each([
      ["a class that doesn't set name", class PaymentDeclinedError extends Error {}, "Error"],
      ["a subclass of a built-in error", class BadInput extends TypeError {}, "TypeError"],
      [
        "a class that sets name",
        class Declined extends Error {
          name = "PaymentDeclinedError";
        },
        "PaymentDeclinedError",
      ],
      ["a built-in error", TypeError, "TypeError"],
      ["a plain Error", Error, "Error"],
    ])("names the error type for %s", async (_, ErrorClass, expected) => {
      flow({ name: "wf" }, (ctx) =>
        ctx.step("charge_card", () => {
          throw new ErrorClass("declined");
        }),
      );
      await serve("wf");

      const result = await server.execute();
      expect(result.error).toMatchObject({ errorName: expected });
      expect(server.lastCallback().error?.details).toBe(
        `Step 'charge_card' failed with ${expected}: declined`,
      );
      expect(server.steps.get(0)?.error?.name).toBe(expected);
    });

    it("preserves error construction without a step name", () => {
      const wire = {
        name: "PaymentError",
        message: "declined",
        stack: "original stack",
        data: '{"code":"card_declined"}',
      };
      expect(new StepError(wire)).toMatchObject({
        name: "StepError",
        errorName: "PaymentError",
        stepName: undefined,
        originalMessage: "declined",
        message: "declined",
        stack: wire.stack,
        data: { code: "card_declined" },
      });
      expect(
        StepError.fromTaskError({ details: "task failed", stack_trace: "task stack" }),
      ).toMatchObject({
        name: "StepError",
        errorName: "TaskError",
        stepName: undefined,
        originalMessage: "task failed",
        message: "task failed",
        stack: "task stack",
      });
    });

    it("records an exhausted step's error and rethrows it on replay", async () => {
      let calls = 0;
      class PaymentError extends Error {
        code = "card_declined";
        name = "PaymentError";
      }
      const original = new PaymentError("declined");
      const recovered = vi.fn(() => "support notified");
      function charge(): never {
        calls++;
        throw original;
      }
      flow({ name: "wf" }, async (ctx) => {
        try {
          await ctx.step("charge", charge, [], { retry: { maxRetries: 1, waitDurationMs: 0 } });
        } catch (e) {
          expect(e).toBeInstanceOf(StepError);
          if (!(e instanceof StepError)) throw e;
          expect(e.data).toEqual({ code: "card_declined", name: "PaymentError" });
          expect(e.stack).toBe(original.stack);
          const recovery = await ctx.step("notify_support", recovered);
          return [e.errorName, e.message, recovery];
        }
      });
      await serve("wf");
      await server.execute();
      const expected = [
        "PaymentError",
        "Step 'charge' failed with PaymentError: declined",
        "support notified",
      ];
      expect(server.output()).toEqual(expected);
      expect(calls).toBe(2);
      // The last failure ends the step as its final attempt, after attempt 0.
      const final = server.inline("complete")[0]?.outcome.final_attempt;
      expect(final?.attempt).toBe(1);
      expect(final?.data).toBeUndefined();
      expect(unb64(final?.error.data ?? "")).toMatchObject({
        name: "PaymentError",
        message: "declined",
      });
      expect(server.stepAttempts.map((a) => a.attempt)).toEqual([0, 1]);

      await server.execute();
      expect(server.output()).toEqual(expected);
      expect(calls).toBe(2);
      expect(recovered).toHaveBeenCalledTimes(1);
      expect(server.inline("start")).toHaveLength(2);
      expect(server.inline("complete")).toHaveLength(2);
    });

    it("continues attempt numbering from history after a crash", async () => {
      let calls = 0;
      function flaky() {
        calls++;
        throw new Error("again");
      }
      flow({ name: "wf" }, async (ctx) => {
        try {
          return await ctx.step("flaky", flaky, [], {
            retry: { maxRetries: 2, waitDurationMs: 0 },
          });
        } catch (e) {
          return (e as Error).message;
        }
      });
      await serve("wf");
      server.attempt = 1;
      server.steps.set(0, {
        step_key: { seq: 0 },
        type: "inline",
        task_name: "flaky",
        workflow_attempt: 0,
        input: b64([]),
        started_at: new Date().toISOString(),
      });
      server.stepAttempts.push({
        step_key: { seq: 0 },
        attempt: 0,
        workflow_attempt: 0,
        error: { name: "Error", message: "first" },
        ended_at: new Date().toISOString(),
      });

      await server.execute();
      expect(server.inline("start")).toHaveLength(0);
      expect(server.inline("attempt").map((a) => a.attempt)).toEqual([1]);
      expect(calls).toBe(2);
      expect(server.output()).toBe("Step 'flaky' failed with Error: again");
      expect(server.steps.get(0)?.workflow_attempt).toBe(1);
    });

    it("records the workflow attempt that completed a step, not the one that started it", async () => {
      let calls = 0;
      function work() {
        calls++;
        return "ok";
      }
      flow({ name: "wf" }, (ctx) =>
        ctx.step("work", work, [], { retry: { maxRetries: 1, waitDurationMs: 0 } }),
      );
      await serve("wf");
      server.attempt = 2;
      server.steps.set(0, {
        step_key: { seq: 0 },
        type: "inline",
        task_name: "work",
        workflow_attempt: 0,
        input: b64([]),
        started_at: new Date().toISOString(),
      });

      await server.execute();
      expect(calls).toBe(1);
      const outcome = server.inline("complete")[0]?.outcome;
      expect(outcome?.final_attempt).toBeUndefined();
      expect(unb64(outcome?.output?.data ?? "")).toEqual(["ok"]);
      expect(server.steps.get(0)?.workflow_attempt).toBe(2);
    });

    it("fails the run with the last recorded error when retries ran out before a crash", async () => {
      const fn = vi.fn(function step() {
        return 1;
      });
      flow({ name: "wf" }, async (ctx) => {
        try {
          return await ctx.step("step", fn, []);
        } catch {
          return "swallowed";
        }
      });
      await serve("wf");
      server.attempt = 1;
      server.steps.set(0, {
        step_key: { seq: 0 },
        type: "inline",
        task_name: "step",
        workflow_attempt: 0,
        input: b64([]),
        started_at: new Date().toISOString(),
      });
      const recorded: StepAttemptRecord = {
        step_key: { seq: 0 },
        attempt: 0,
        workflow_attempt: 0,
        error: { name: "Error", message: "recorded" },
        started_at: new Date().toISOString(),
        ended_at: new Date().toISOString(),
      };
      server.stepAttempts.push(recorded);

      const { error } = await server.execute();
      expect(fn).not.toHaveBeenCalled();
      expect(error).toBeInstanceOf(FlowFailedError);
      expect(server.lastCallback().error?.details).toContain("past its 0 retries");
      // The step completes at a new attempt number with the recorded error.
      const final = server.inline("complete")[0]?.outcome.final_attempt;
      expect(final?.attempt).toBe(1);
      expect(unb64(final?.error.data ?? "")).toEqual(recorded.error);
      expect(server.steps.get(0)?.completed_at).toBeDefined();
    });

    it("counts an attempt cut off by a crash toward the step's retries", async () => {
      let calls = 0;
      function flaky() {
        calls++;
        if (calls === 1) throw new Error("again");
        return "ok";
      }
      flow({ name: "wf" }, (ctx) =>
        ctx.step("flaky", flaky, [], { retry: { maxRetries: 2, waitDurationMs: 0 } }),
      );
      await serve("wf");
      server.attempt = 1;
      server.steps.set(0, {
        step_key: { seq: 0 },
        type: "inline",
        task_name: "flaky",
        workflow_attempt: 0,
        input: b64([]),
        started_at: new Date().toISOString(),
      });

      await server.execute();
      expect(server.output()).toBe("ok");
      expect(calls).toBe(2);
      // A crash cut off attempt 0, so replay runs attempts 1 and 2.
      expect(server.inline("attempt").map((a) => a.attempt)).toEqual([1]);
    });

    it("fails the run when a crash cut off the step's last attempt, even if caught", async () => {
      const fn = vi.fn(function step() {
        return 1;
      });
      flow({ name: "wf" }, async (ctx) => {
        try {
          return await ctx.step("step", fn, []);
        } catch {
          return "swallowed";
        }
      });
      await serve("wf");
      server.attempt = 1;
      server.steps.set(0, {
        step_key: { seq: 0 },
        type: "inline",
        task_name: "step",
        workflow_attempt: 0,
        input: b64([]),
        started_at: new Date().toISOString(),
      });

      const { error } = await server.execute();
      expect(fn).not.toHaveBeenCalled();
      expect(error).toBeInstanceOf(FlowFailedError);
      expect(server.lastCallback().error?.details).toContain("past its 0 retries");
      const final = server.inline("complete")[0]?.outcome.final_attempt;
      expect(final?.attempt).toBe(1);
      expect(unb64(final?.error.data ?? "")).toMatchObject({ name: "FlowFailedError" });
      expect(server.steps.get(0)?.completed_at).toBeDefined();
    });

    it("adopts the outcome that won when another writer completed first", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("race", () => "mine"));
      await serve("wf");
      server.beforeInline = (kind, body) => {
        const row = server.steps.get(body.key?.seq);
        if (kind === "complete" && row) {
          row.completed_at = new Date().toISOString();
          row.output = b64(["theirs"]);
        }
      };
      await server.execute();
      expect(server.output()).toBe("theirs");
    });

    it("adopts a json_zstd outcome that won", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("race", () => "mine"));
      await serve("wf");
      server.beforeInline = (kind, body) => {
        const row = server.steps.get(body.key?.seq);
        if (kind === "complete" && row) {
          row.completed_at = new Date().toISOString();
          row.output = PYTHON_ZSTD['["winner"]'];
          row.output_serializer = 2;
        }
      };
      await server.execute();
      expect(server.output()).toBe("winner");
    });

    it("adopts a json_zstd step that completed before it started", async () => {
      const work = vi.fn((_key: string) => "mine");
      flow({ name: "wf" }, (ctx) => ctx.step("race", work, ["a"]));
      await serve("wf");
      server.beforeInline = (kind) => {
        if (kind !== "start") return;
        server.steps.set(0, {
          step_key: { seq: 0 },
          type: "inline",
          task_name: "race",
          workflow_attempt: 0,
          input: PYTHON_ZSTD['["a"]'],
          input_serializer: 2,
          output: PYTHON_ZSTD['["winner"]'],
          output_serializer: 2,
          started_at: new Date().toISOString(),
          completed_at: new Date().toISOString(),
          completion_batch: 1,
        });
      };
      await server.execute();
      expect(server.output()).toBe("winner");
      expect(work).not.toHaveBeenCalled();
    });
  });

  describe("call rules", () => {
    it("runs parallel steps", async () => {
      flow({ name: "wf" }, (ctx) => Promise.all([ctx.step("a", () => 1), ctx.step("b", () => 2)]));
      await serve("wf");
      await server.execute();
      expect(server.output()).toEqual([1, 2]);
    });

    it("fails the run on a ctx call from inside an inline step", async () => {
      const inner = vi.fn(() => 1);
      flow({ name: "wf" }, async (ctx) => {
        try {
          await ctx.step("nested", () => ctx.step("inner", inner), {
            retry: { maxRetries: 3, waitDurationMs: 0 },
          });
        } catch {
          return "caught";
        }
      });
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(WITHIN_STEP_RE);
      expect(inner).not.toHaveBeenCalled();
      // The outer step isn't retried, and its failure isn't recorded.
      expect(server.stepAttempts).toEqual([]);
      expect(server.inline("complete")).toEqual([]);
    });

    it("doesn't record a step that caught its own nested ctx call", async () => {
      flow({ name: "wf" }, (ctx) =>
        ctx.step("nested", () => {
          try {
            ctx.step("inner", () => 1);
          } catch {
            // Swallowed by the step, but the run still fails.
          }
          return "done";
        }),
      );
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(WITHIN_STEP_RE);
      expect(server.inline("complete")).toEqual([]);
    });

    it.each([
      ["a sleep under 5 seconds", (ctx: FlowContext) => ctx.sleep("4s")],
      ["a sleep over 30 days", (ctx: FlowContext) => ctx.sleep("31d")],
      ["a step without a name", (ctx: FlowContext) => (ctx.step as any)(() => 1)],
      ["a step with an empty name", (ctx: FlowContext) => ctx.step("", () => 1)],
    ])("fails the run on %s from inside a step, even if the step catches it", async (_, call) => {
      flow({ name: "wf" }, (ctx) =>
        ctx.step("nested", () => {
          try {
            call(ctx);
          } catch {
            // Swallowed by the step, but the run still fails.
          }
          return "done";
        }),
      );
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(WITHIN_STEP_RE);
      expect(server.inline("complete")).toEqual([]);
    });

    it.each([
      ["a sleep under 5 seconds", (ctx: FlowContext) => ctx.sleep("4s")],
      ["a step without a name", (ctx: FlowContext) => (ctx.step as any)(() => 1)],
    ])("doesn't throw on %s after the attempt stopped", async (_, call) => {
      let resume = () => {};
      const resumed = new Promise<void>((resolve) => {
        resume = resolve;
      });
      let late: unknown = "not called";
      flow({ name: "wf" }, async (ctx) => {
        // `resumed` lets the flow run on after the wait on the sleep suspends the attempt.
        await Promise.race([ctx.sleep("2d"), resumed]);
        try {
          call(ctx);
          late = "no error";
        } catch (error) {
          late = error;
        }
      });
      await serve("wf");
      server.sleepsDue = false;
      expect(await server.execute()).toEqual({ outcome: "stopped" });
      resume();
      await new Promise((resolve) => setTimeout(resolve, 0));
      expect(late).toBe("no error");
      expect(server.callbacks).toHaveLength(0);
    });

    it("doesn't retry a step whose delayed ctx call stopped the run", async () => {
      const outer = vi.fn();
      let release = () => {};
      const released = new Promise<void>((resolve) => {
        release = resolve;
      });
      flow({ name: "wf" }, (ctx) =>
        ctx.step(
          "nested",
          () => {
            outer();
            // Registered inside the step, so it still runs as part of it.
            released.then(() => ctx.step("inner", () => 1)).catch(() => {});
            throw new Error("boom");
          },
          { retry: { maxRetries: 3, waitDurationMs: 0 } },
        ),
      );
      await serve("wf");
      // The nested call lands while the failed attempt is being recorded.
      server.beforeInline = (kind) => {
        if (kind === "attempt") {
          release();
        }
      };
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(WITHIN_STEP_RE);
      expect(outer).toHaveBeenCalledTimes(1);
      expect(server.inline("complete")).toEqual([]);
    });

    it("requires the step's name first", async () => {
      flow({ name: "wf" }, (ctx) => (ctx.step as any)(() => 1));
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(NAME_FIRST_RE);
    });

    it("rejects an empty step name", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("", () => 1));
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(EMPTY_NAME_RE);
    });

    it("points ctx.invoke at ctx.step when given a function", async () => {
      flow({ name: "wf" }, (ctx) => (ctx.invoke as any)(() => 1));
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(USE_STEP_RE);
    });

    it("points ctx.step at ctx.invoke when given a task", async () => {
      const invoice = task({ name: "invoice" }, () => 1);
      flow({ name: "wf" }, (ctx) => (ctx.step as any)("invoice", invoice));
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(USE_INVOKE_RE);
    });

    it("points ctx.step at ctx.invoke when given a workflow", async () => {
      const child = flow({ name: "child" }, async () => 1);
      flow({ name: "wf" }, (ctx) => (ctx.step as any)("child", child));
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(USE_INVOKE_FOR_WORKFLOW_RE);
    });
  });

  describe("determinism", () => {
    function recorded(row: Partial<StepRecord>): void {
      server.attempt = 1;
      server.steps.set(0, {
        step_key: { seq: 0 },
        type: "inline",
        task_name: "lookup",
        workflow_attempt: 0,
        input: b64(["a"]),
        output: b64(["recorded"]),
        started_at: new Date().toISOString(),
        completed_at: new Date().toISOString(),
        completion_batch: 1,
        ...row,
      });
    }

    function lookup(key: string) {
      return key;
    }

    it("fails the run when a completed step has no recorded batch", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, ["a"]));
      await serve("wf");
      recorded({ completion_batch: undefined });
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(NO_BATCH_RE);
    });

    it("replays a json_zstd output without running the step", async () => {
      const chargeCard = vi.fn((_amount: number) => "ch_new");
      flow({ name: "wf" }, async (ctx) => ({
        results: [await ctx.step("charge_card", chargeCard, [100])],
      }));
      await serve("wf");
      recorded({
        task_name: "charge_card",
        input: b64([100]),
        output: PYTHON_ZSTD['["ch_123"]'],
        output_serializer: 2,
      });
      await server.execute();
      expect(server.output()).toEqual({ results: ["ch_123"] });
      expect(chargeCard).not.toHaveBeenCalled();
      expect(server.paths()).toEqual(["/input", "/callback"]);
    });

    it("compares a json_zstd input with the new call", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, ["a"]));
      await serve("wf");
      recorded({ input: PYTHON_ZSTD['["a"]'], input_serializer: 2 });
      await server.execute();
      expect(server.output()).toBe("recorded");
    });

    it("reports a changed input against the decompressed recorded one", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, ["b"]));
      await serve("wf");
      recorded({ input: PYTHON_ZSTD['["a"]'], input_serializer: 2 });
      await server.execute();
      const determinism = server.lastCallback().error?.determinism;
      expect(determinism?.kind).toBe("input_hash");
      expect(determinism?.expected).toBe('inline lookup("a")');
    });

    it("fails the run before the flow body runs when the runtime has no zstd", async () => {
      const body = vi.fn((ctx: FlowContext) => ctx.step("lookup", lookup, ["a"]));
      flow({ name: "wf" }, body);
      await serve("wf");
      vi.mocked(requireZstd).mockRejectedValueOnce(
        new FlowFailedError("durable flow steps need zstd"),
      );
      const { error } = await server.execute();
      expect(error).toBeInstanceOf(FlowFailedError);
      expect(body).not.toHaveBeenCalled();
      expect(server.inline("start")).toEqual([]);
      expect(server.lastCallback().error?.details).toBe("durable flow steps need zstd");
    });

    it("fails the run for a step payload serializer it doesn't know", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, ["a"]));
      await serve("wf");
      recorded({ output_serializer: 3 });
      const { error } = await server.execute();
      expect(error).toBeInstanceOf(FlowFailedError);
      expect(server.lastCallback().error?.details).toBe("unsupported step payload serializer: 3");
    });

    it("matches inputs regardless of key order", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, [{ b: 1, a: 2 } as any]));
      await serve("wf");
      recorded({ input: b64([{ a: 2, b: 1 }]) });
      await server.execute();
      expect(server.output()).toBe("recorded");
    });

    it("catches a change past the length shown in the error message", async () => {
      // The error's expected/actual text is cut off, but the comparison isn't.
      const prefix = "a".repeat(1000);
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, [`${prefix}new`]));
      await serve("wf");
      recorded({ input: b64([`${prefix}old`]) });
      await server.execute();

      const determinism = server.lastCallback().error?.determinism;
      expect(determinism?.kind).toBe("input_hash");
      expect(determinism?.expected).toBe(determinism?.actual);
    });

    it("fails the run when a step's input changed, even if the error is caught", async () => {
      flow({ name: "wf" }, async (ctx) => {
        try {
          await ctx.step("lookup", lookup, ["b"]);
        } catch {
          return "swallowed";
        }
      });
      await serve("wf");
      recorded({});
      const { error } = await server.execute();

      expect(error).toBeDefined();
      const callback = server.lastCallback().error;
      expect(callback?.reason).toBe("DeterminismError");
      expect(callback?.determinism).toMatchObject({
        step_key: { seq: 0 },
        kind: "input_hash",
        expected: 'inline lookup("a")',
        actual: 'inline lookup("b")',
      });
    });

    it("fails the run when a step's type changed", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, ["a"]));
      await serve("wf");
      recorded({ type: "sleep", task_name: "", input: b64(1000) });
      await server.execute();
      expect(server.lastCallback().error?.determinism?.kind).toBe("type");
    });

    it.each([
      {
        type: "invoked",
        task_name: "lookup",
        expected: "invoked lookup(<missing recorded input>)",
      },
      { type: "sleep", task_name: "", expected: "sleep(<missing recorded input>ms)" },
    ] as const)("describes a recorded $type step with no input as missing", async (row) => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, ["a"]));
      await serve("wf");
      recorded({ type: row.type, task_name: row.task_name, input: undefined });
      await server.execute();
      expect(server.lastCallback().error?.determinism).toMatchObject({
        kind: "type",
        expected: row.expected,
        actual: 'inline lookup("a")',
      });
    });

    it("fails the run on an unknown step type", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, ["a"]));
      await serve("wf");
      recorded({ type: "timer" });
      await server.execute();
      expect(server.lastCallback().error?.determinism?.kind).toBe("unknown_type");
    });

    it("reports an open step's latest recorded workflow attempt", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, ["b"]));
      await serve("wf");
      recorded({ output: undefined, completed_at: undefined });
      server.attempt = 3;
      server.stepAttempts.push({
        step_key: { seq: 0 },
        attempt: 0,
        workflow_attempt: 2,
        error: { name: "Error", message: "first" },
        ended_at: new Date().toISOString(),
      });
      await server.execute();
      expect(server.lastCallback().error?.determinism?.workflow_attempt).toBe(2);
    });

    it("leaves out the workflow attempt for an open step with no recorded attempts", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("lookup", lookup, ["b"]));
      await serve("wf");
      recorded({ output: undefined, completed_at: undefined });
      await server.execute();
      const determinism = server.lastCallback().error?.determinism;
      expect(determinism?.kind).toBe("input_hash");
      expect(determinism?.workflow_attempt).toBeUndefined();
    });
  });

  describe("ctx.invoke", () => {
    const subtasks = () =>
      server.requests
        .filter((r) => r.path === "/run-subtask")
        .map((r) => [
          r.body.step_key,
          r.body.task_name,
          unb64(r.body.input),
          r.body.idempotency_key,
        ]);
    it("sends a large task input as JSON", async () => {
      const big = "x".repeat(2000);
      const invoice = task({ name: "invoice" }, (_ctx, id: string) => id);
      flow({ name: "wf" }, (ctx) => ctx.invoke(invoice, [big]));
      await serve("wf");
      await server.execute();
      expect(subtasks()).toEqual([[{ seq: 0 }, "invoice", [big], undefined]]);
    });

    describe("starting", () => {
      it("starts the task, waits for its result and memoizes it on replay", async () => {
        const invoice = task({ name: "invoice" }, (_ctx, id: string) => id);
        flow({ name: "wf" }, (ctx) => ctx.invoke(invoice, ["o-1"]));
        await serve("wf");

        expect(await server.execute()).toEqual({ outcome: "completed" });
        expect(server.output()).toBe("child result");
        expect(subtasks()).toEqual([[{ seq: 0 }, "invoice", ["o-1"], undefined]]);
        expect(waits()).toEqual([[{ seq: 0 }]]);

        server.requests.length = 0;
        await server.execute();
        expect(server.output()).toBe("child result");
        expect(server.paths()).toEqual(["/input", "/callback"]);
      });
    });

    describe("waiting", () => {
      it("waits only once the workflow awaits the result", async () => {
        const invoice = task({ name: "invoice" }, (_ctx, id: string) => id);
        flow({ name: "wf" }, async (ctx) => {
          const pending = ctx.invoke(invoice, ["o-1"]);
          await ctx.step("between", () => 1);
          return pending;
        });
        await serve("wf");

        await server.execute();
        expect(server.output()).toBe("child result");
        // The task and the inline step start in either order; the wait comes after both.
        const [input, ...rest] = server.paths();
        expect(input).toBe("/input");
        expect(rest.slice(0, 3).sort()).toEqual([
          "/run-subtask",
          "/step-inline/complete",
          "/step-inline/start",
        ]);
        expect(rest.slice(3)).toEqual(["/wait", "/callback"]);
      });

      it("keeps a task running across a suspended sleep and waits on it after the replay", async () => {
        const invoice = task({ name: "invoice" }, (_ctx, id: string) => id);
        flow({ name: "wf" }, async (ctx) => {
          const pending = ctx.invoke(invoice, ["o-1"]);
          await ctx.sleep("1m");
          return pending;
        });
        await serve("wf");
        server.sleepsDue = false;

        expect(await server.execute()).toEqual({ outcome: "stopped" });
        const [input, ...rest] = server.paths();
        expect(input).toBe("/input");
        expect(rest.slice(0, 2).sort()).toEqual(["/run-subtask", "/step-sleep"]);
        expect(rest.slice(2)).toEqual(["/wait"]);
        expect(waits()).toEqual([[{ seq: 1 }]]);

        server.sleepsDue = true;
        server.requests.length = 0;
        expect(await server.execute()).toEqual({ outcome: "completed" });
        expect(server.output()).toBe("child result");
        expect(server.paths()).toEqual(["/input", "/step-sleep", "/wait", "/wait", "/callback"]);
        expect(waits()).toEqual([[{ seq: 1 }], [{ seq: 0 }]]);
      });
    });

    describe("replay", () => {
      it("suspends while the task runs and reattaches to it on replay", async () => {
        const invoice = task({ name: "invoice" }, (_ctx, id: string) => id);
        flow({ name: "wf" }, async (ctx) => {
          const first = await ctx.invoke(invoice, ["a"]);
          const second = await ctx.invoke(invoice, ["b"]);
          return [first, second];
        });
        await serve("wf");
        server.wait = () => ({ action: "suspending" });

        expect(await server.execute()).toEqual({ outcome: "stopped" });
        expect(server.callbacks).toEqual([]);
        expect(server.paths()).toEqual(["/input", "/run-subtask", "/wait"]);

        server.requests.length = 0;
        server.wait = (childRunId) => ({
          action: "done",
          complete: { output: b64([childRunId]) },
        });
        expect(await server.execute()).toEqual({ outcome: "completed" });
        expect(server.output()).toEqual(["child-0", "child-1"]);
        // The first task was already started, so the replay only waits on it.
        expect(server.paths()).toEqual(["/input", "/wait", "/run-subtask", "/wait", "/callback"]);
      });

      it("starts only the missing step when a replay finds a gap in history", async () => {
        const invoice = task({ name: "invoice" }, (_ctx, id: string) => id);
        flow({ name: "wf" }, (ctx) =>
          Promise.all(["a", "b", "c"].map((id) => ctx.invoke(invoice, [id]))),
        );
        await serve("wf");
        // Seq 0 and 2 started before a crash; seq 1's start never landed.
        server.attempt = 1;
        for (const [seq, id] of [
          [0, "a"],
          [2, "c"],
        ] as const) {
          server.steps.set(seq, {
            step_key: { seq },
            type: "invoked",
            task_name: "invoice",
            workflow_attempt: 0,
            input: b64([id]),
            child_run_id: `child-${seq}`,
            started_at: new Date().toISOString(),
          });
        }

        await server.execute();
        expect(server.output()).toEqual(["child result", "child result", "child result"]);
        expect(subtasks()).toEqual([[{ seq: 1 }, "invoice", ["b"], undefined]]);
        expect(waits()).toEqual([[{ seq: 0 }, { seq: 1 }, { seq: 2 }]]);
      });

      it("rejects with a StepError the workflow can catch when the task fails", async () => {
        const invoice = task({ name: "invoice" }, (_ctx, id: string) => id);
        flow({ name: "wf" }, async (ctx) => {
          try {
            return await ctx.invoke(invoice, ["o-1"]);
          } catch (error) {
            return error instanceof StepError ? `caught: ${error.message}` : "wrong error";
          }
        });
        await serve("wf");
        server.wait = () => ({ action: "done", error: { details: "card declined" } });

        await server.execute();
        expect(server.output()).toBe("caught: card declined");

        // A replay rethrows the recorded failure without waiting again.
        server.requests.length = 0;
        await server.execute();
        expect(server.output()).toBe("caught: card declined");
        expect(server.paths()).toEqual(["/input", "/callback"]);
      });
    });

    describe("call checks", () => {
      it("fails the run when a replay invokes with different arguments", async () => {
        const invoice = task({ name: "invoice" }, (_ctx, id: string) => id);
        let id = "a";
        flow({ name: "wf" }, (ctx) => ctx.invoke(invoice, [id]));
        await serve("wf");
        await server.execute();

        id = "b";
        await server.execute();
        const determinism = server.lastCallback().error?.determinism;
        expect(determinism?.kind).toBe("input_hash");
        expect(determinism?.expected).toBe('invoked invoice("a")');
        expect(determinism?.actual).toBe('invoked invoice("b")');
      });

      it("fails the run when a step's function invokes a task", async () => {
        const invoice = task({ name: "invoice" }, (_ctx, id: string) => id);
        flow({ name: "wf" }, (ctx) => ctx.step("nested", () => ctx.invoke(invoice, ["o-1"])));
        await serve("wf");
        await server.execute();
        expect(server.lastCallback().error?.details).toMatch(WITHIN_STEP_RE);
        expect(server.paths()).not.toContain("/run-subtask");
      });

      it("fails the run when the task's arguments can't be encoded", async () => {
        const invoice = task({ name: "invoice" }, (_ctx, _id: unknown) => 1);
        const circular: any = {};
        circular.self = circular;
        flow({ name: "wf" }, (ctx) => ctx.invoke(invoice, [circular]));
        await serve("wf");
        await server.execute();
        expect(server.lastCallback().error?.details).toMatch(CIRCULAR_ENCODING_RE);
        expect(server.paths()).not.toContain("/run-subtask");
      });

      it("fails the run when the workflow isn't registered", async () => {
        const gone = flow({ name: "gone" }, () => 1);
        flow({ name: "wf" }, (ctx) => ctx.invoke(gone));
        TaskRegistry.getInstance().register(() => 1, { name: "gone" });
        await serve("wf");
        await server.execute();
        expect(server.lastCallback().error?.details).toMatch(UNREGISTERED_WORKFLOW_RE);
        expect(server.paths()).not.toContain("/run-subtask");
      });
    });

    describe("a child workflow", () => {
      it("starts it like a task, waits for its result and memoizes it on replay", async () => {
        const child = flow({ name: "child" }, (_ctx, id: string) => id);
        flow({ name: "wf" }, (ctx) => ctx.invoke(child, ["o-1"]));
        await serve("wf");

        expect(await server.execute()).toEqual({ outcome: "completed" });
        expect(server.output()).toBe("child result");
        expect(subtasks()).toEqual([[{ seq: 0 }, "child", ["o-1"], undefined]]);
        expect(waits()).toEqual([[{ seq: 0 }]]);

        server.requests.length = 0;
        await server.execute();
        expect(server.output()).toBe("child result");
        expect(server.paths()).toEqual(["/input", "/callback"]);
      });

      it("reattaches to a recorded child workflow on replay", async () => {
        const child = flow({ name: "child" }, (_ctx, id: string) => id);
        flow({ name: "wf" }, (ctx) => ctx.invoke(child, ["o-1"]));
        await serve("wf");
        server.attempt = 1;
        server.steps.set(0, {
          step_key: { seq: 0 },
          type: "invoked",
          task_name: "child",
          workflow_attempt: 0,
          input: b64(["o-1"]),
          child_run_id: "frn-child",
          started_at: new Date().toISOString(),
        });
        server.wait = (childRunId) => ({ action: "done", complete: { output: b64([childRunId]) } });

        expect(await server.execute()).toEqual({ outcome: "completed" });
        expect(server.output()).toBe("frn-child");
        expect(server.paths()).toEqual(["/input", "/wait", "/callback"]);
      });

      it("fails the run when a replay invokes a different workflow", async () => {
        const child = flow({ name: "child" }, () => 1);
        const other = flow({ name: "other" }, () => 2);
        let target = child;
        flow({ name: "wf" }, (ctx) => ctx.invoke(target));
        await serve("wf");
        await server.execute();

        target = other;
        await server.execute();
        const determinism = server.lastCallback().error?.determinism;
        expect(determinism?.expected).toBe("invoked child()");
        expect(determinism?.actual).toBe("invoked other()");
      });

      it.each([
        ["fails", "boom"],
        ["is canceled", "canceled"],
      ])("rejects with a StepError when the child workflow %s", async (_case, details) => {
        const child = flow({ name: "child" }, () => 1);
        flow({ name: "wf" }, async (ctx) => {
          try {
            return await ctx.invoke(child);
          } catch (error) {
            return error instanceof StepError ? `caught: ${error.message}` : "wrong error";
          }
        });
        await serve("wf");
        server.wait = () => ({ action: "done", error: { details } });

        await server.execute();
        expect(server.output()).toBe(`caught: ${details}`);
      });
    });
  });

  describe("metadata", () => {
    it("makes a top-level workflow its own root", async () => {
      flow({ name: "wf" }, (ctx) => ctx.metadata);
      await serve("wf");
      server.lineage = { root_task_run_id: "", parent_task_run_id: "" };

      await server.execute();
      expect(server.output()).toEqual({ flowRunId: "trn-wf", rootFlowRunId: "trn-wf" });
    });

    it("reports a child workflow's root and parent", async () => {
      flow({ name: "wf" }, (ctx) => ctx.metadata);
      await serve("wf");
      server.lineage = { root_task_run_id: "frn-root", parent_task_run_id: "frn-parent" };

      await server.execute();
      expect(server.output()).toEqual({
        flowRunId: "trn-wf",
        rootFlowRunId: "frn-root",
        parentFlowRunId: "frn-parent",
      });
    });
  });

  describe("ctx.sleep", () => {
    function recorded(input: string): void {
      server.attempt = 1;
      server.steps.set(0, {
        step_key: { seq: 0 },
        type: "sleep",
        task_name: "",
        workflow_attempt: 0,
        input,
        started_at: new Date().toISOString(),
        completed_at: new Date().toISOString(),
        completion_batch: 1,
      });
    }

    it("continues when the sleep is over", async () => {
      flow({ name: "wf" }, async (ctx) => {
        await ctx.sleep("90m");
        return "awake";
      });
      await serve("wf");
      await server.execute();
      expect(server.requests.find((r) => r.path === "/step-sleep")?.body).toEqual({
        step_key: { seq: 0 },
        duration_ms: 5_400_000,
      });
      expect(server.output()).toBe("awake");
    });

    it("stops without a callback when suspending, and skips the sleep after waking", async () => {
      const prep = vi.fn();
      flow({ name: "wf" }, async (ctx) => {
        await ctx.step("prep", prep);
        await ctx.sleep("2d");
        return "awake";
      });
      await serve("wf");
      server.sleepsDue = false;
      expect(await server.execute()).toEqual({ outcome: "stopped" });
      expect(server.callbacks).toHaveLength(0);

      // Wake: the open sleep is renewed, and is due, so /wait completes it.
      server.sleepsDue = true;
      server.requests.length = 0;
      await server.execute();
      expect(server.paths()).toEqual(["/input", "/step-sleep", "/wait", "/callback"]);
      expect(prep).toHaveBeenCalledTimes(1);
      expect(server.output()).toBe("awake");
    });

    describe("an open sleep", () => {
      it("doesn't stop the flow on a sleep it never awaits", async () => {
        flow({ name: "wf" }, async (ctx) => {
          ctx.sleep("1h");
          return ctx.step("after", () => "done");
        });
        await serve("wf");

        expect(await server.execute()).toEqual({ outcome: "completed" });
        expect(server.output()).toBe("done");
        expect(waits()).toEqual([]);
      });

      it("waits on an awaited sleep by its step key, and wakes through /wait", async () => {
        flow({ name: "wf" }, async (ctx) => {
          await ctx.step("prep", () => 1);
          await ctx.sleep("1h");
          return "awake";
        });
        await serve("wf");
        server.sleepsDue = false;

        expect(await server.execute()).toEqual({ outcome: "stopped" });
        expect(server.callbacks).toEqual([]);
        expect(waits()).toEqual([[{ seq: 1 }]]);

        server.sleepsDue = true;
        server.requests.length = 0;
        expect(await server.execute()).toEqual({ outcome: "completed" });
        expect(server.output()).toBe("awake");
        expect(server.paths()).toEqual(["/input", "/step-sleep", "/wait", "/callback"]);
      });
    });

    it("posts an open sleep again on replay", async () => {
      flow({ name: "wf" }, async (ctx) => {
        await ctx.sleep("1m");
        return "awake";
      });
      await serve("wf");
      server.sleepsDue = false;
      await server.execute();

      server.sleepsDue = true;
      server.requests.length = 0;
      await server.execute();
      expect(server.paths()).toEqual(["/input", "/step-sleep", "/wait", "/callback"]);
      expect(server.output()).toBe("awake");
    });

    it("fails the run when a replayed sleep's duration changed", async () => {
      flow({ name: "wf" }, (ctx) => ctx.sleep("20s"));
      await serve("wf");
      recorded(b64(10_000));
      await server.execute();
      expect(server.lastCallback().error?.determinism).toMatchObject({
        kind: "input_hash",
        expected: "sleep(10000ms)",
        actual: "sleep(20000ms)",
      });
    });

    it.each([
      ["a number of milliseconds", 5_400_000],
      ["a Temporal.Duration", temporalDuration(5_400_000)],
    ])("takes %s", async (_name, duration) => {
      flow({ name: "wf" }, async (ctx) => {
        await ctx.sleep(duration);
        return "awake";
      });
      await serve("wf");
      await server.execute();
      expect(server.requests.find((r) => r.path === "/step-sleep")?.body).toEqual({
        step_key: { seq: 0 },
        duration_ms: 5_400_000,
      });
      expect(server.output()).toBe("awake");
    });

    it("replays a sleep written in another form with the same duration", async () => {
      flow({ name: "wf" }, async (ctx) => {
        await ctx.sleep(temporalDuration(10_000, "PT10S"));
        return "awake";
      });
      await serve("wf");
      recorded(b64(10_000));
      await server.execute();
      expect(server.output()).toBe("awake");
    });

    it.each([
      ["31d", "31d" as SleepDuration],
      ["a number", 31 * 86_400_000],
      ["a Temporal.Duration", temporalDuration(31 * 86_400_000, "P31D")],
    ])("rejects a sleep over 30 days as %s", async (_name, duration) => {
      flow({ name: "wf" }, (ctx) => ctx.sleep(duration));
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(SLEEP_LIMIT_RE);
      expect(server.paths()).toEqual(["/input", "/callback"]);
    });

    it.each([
      ["4s", "4s" as SleepDuration],
      ["a number", 4999],
      ["a Temporal.Duration", temporalDuration(4999, "PT4.999S")],
    ])("rejects a sleep under 5 seconds as %s", async (_name, duration) => {
      flow({ name: "wf" }, (ctx) => ctx.sleep(duration));
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(SLEEP_MINIMUM_RE);
      expect(server.paths()).toEqual(["/input", "/callback"]);
    });

    it("takes a sleep of exactly 5 seconds", async () => {
      flow({ name: "wf" }, async (ctx) => {
        await ctx.sleep("5s");
        return "awake";
      });
      await serve("wf");
      await server.execute();
      expect(server.requests.find((r) => r.path === "/step-sleep")?.body.duration_ms).toBe(5000);
    });

    it("reports a system error once renderd's 503s use up the retries", async () => {
      // Exercise all transport attempts, shortening only their backoff.
      const setTimeout = globalThis.setTimeout;
      vi.spyOn(globalThis, "setTimeout").mockImplementation((callback, _ms, ...args) =>
        setTimeout(callback, 0, ...args),
      );
      vi.spyOn(console, "warn").mockImplementation(() => {});
      flow({ name: "wf" }, async (ctx) => {
        await ctx.sleep("1m");
        return "awake";
      });
      await serve("wf");
      server.inject.set("/step-sleep", {
        status: 503,
        body: { message: "workflow execution is paused" },
        remaining: 25,
      });

      const { error } = await server.execute();
      expect(error).toBeInstanceOf(UnreportedError);
      expect(server.paths().filter((p) => p === "/step-sleep")).toHaveLength(25);
      expect(server.callbacks).toHaveLength(1);
      expect(server.lastCallback().error).toMatchObject({
        reason: "system_error",
        details: expect.stringContaining("workflow execution is paused"),
      });
    });
  });

  describe("ctx.waitForSignal", () => {
    function recordedSignal(name: string, completed: boolean, output?: string): void {
      server.attempt = 1;
      server.steps.set(0, {
        step_key: { seq: 0 },
        type: "signal",
        task_name: "",
        signal_channel: name,
        workflow_attempt: 0,
        output,
        started_at: new Date().toISOString(),
        ...(completed ? { completed_at: new Date().toISOString(), completion_batch: 1 } : {}),
      });
    }

    it("registers the signal and returns its payload", async () => {
      flow({ name: "wf" }, async (ctx) => {
        const approval = await ctx.waitForSignal<{ approved: boolean }>("approval");
        return approval.approved ? "approved" : "rejected";
      });
      await serve("wf");
      server.signals.set("approval", b64([{ approved: true }]));

      await server.execute();
      expect(server.requests.find((r) => r.path === "/step-signal")?.body).toEqual({
        step_key: { seq: 0 },
        signal_channel: "approval",
      });
      expect(waits()).toEqual([[{ seq: 0 }]]);
      expect(server.output()).toBe("approved");
    });

    it("resolves to undefined for a signal with no payload", async () => {
      flow({ name: "wf" }, async (ctx) => ({ payload: await ctx.waitForSignal("go") }));
      await serve("wf");
      server.signals.set("go", undefined);
      await server.execute();
      expect(server.output()).toEqual({});
    });

    it("suspends until the signal arrives, then resumes without registering it again", async () => {
      const prep = vi.fn();
      flow({ name: "wf" }, async (ctx) => {
        await ctx.step("prep", prep);
        return ctx.waitForSignal("approval");
      });
      await serve("wf");

      expect(await server.execute()).toEqual({ outcome: "stopped" });
      expect(server.callbacks).toEqual([]);

      server.signals.set("approval", b64(["yes"]));
      server.requests.length = 0;
      expect(await server.execute()).toEqual({ outcome: "completed" });
      expect(server.paths()).toEqual(["/input", "/wait", "/callback"]);
      expect(prep).toHaveBeenCalledTimes(1);
      expect(server.output()).toBe("yes");
    });

    it("replays a received signal from history without waiting", async () => {
      flow({ name: "wf" }, (ctx) => ctx.waitForSignal("approval"));
      await serve("wf");
      recordedSignal("approval", true, b64(["recorded"]));
      await server.execute();
      expect(server.paths()).toEqual(["/input", "/callback"]);
      expect(server.output()).toBe("recorded");
    });

    it("waits on a recorded open signal", async () => {
      flow({ name: "wf" }, (ctx) => ctx.waitForSignal("approval"));
      await serve("wf");
      recordedSignal("approval", false);
      expect(await server.execute()).toEqual({ outcome: "stopped" });
      expect(server.paths()).toEqual(["/input", "/wait"]);
    });

    it("doesn't stop the flow on a signal it never awaits", async () => {
      flow({ name: "wf" }, async (ctx) => {
        ctx.waitForSignal("maybe");
        return ctx.step("after", () => "done");
      });
      await serve("wf");
      expect(await server.execute()).toEqual({ outcome: "completed" });
      expect(server.output()).toBe("done");
      expect(waits()).toEqual([]);
    });

    it("races a signal against a sleep", async () => {
      flow({ name: "wf" }, (ctx) =>
        Promise.race([ctx.waitForSignal("approval"), ctx.sleep("1h").then(() => "timed out")]),
      );
      await serve("wf");
      server.sleepsDue = false;
      server.signals.set("approval", b64(["approved"]));
      await server.execute();
      expect(waits()).toEqual([[{ seq: 0 }, { seq: 1 }]]);
      expect(server.output()).toBe("approved");
    });

    it("fails the run when a replayed signal's name changed", async () => {
      flow({ name: "wf" }, (ctx) => ctx.waitForSignal("approval"));
      await serve("wf");
      recordedSignal("cancel", true);
      await server.execute();
      expect(server.lastCallback().error?.determinism).toMatchObject({
        kind: "input_hash",
        expected: "signal cancel()",
        actual: "signal approval()",
      });
    });

    it("fails the run when a signal replaces another step type", async () => {
      flow({ name: "wf" }, (ctx) => ctx.waitForSignal("approval"));
      await serve("wf");
      server.attempt = 1;
      server.steps.set(0, {
        step_key: { seq: 0 },
        type: "sleep",
        task_name: "",
        workflow_attempt: 0,
        input: b64(1000),
        started_at: new Date().toISOString(),
        completed_at: new Date().toISOString(),
        completion_batch: 1,
      });
      await server.execute();
      expect(server.lastCallback().error?.determinism?.kind).toBe("type");
    });

    it.each([
      ["an empty channelName", ""],
      ["a non-string channelName", 42],
      ["a name with a slash", "a/b"],
      ["a name over 128 characters", "a".repeat(129)],
    ])("rejects %s", async (_name, name) => {
      flow({ name: "wf" }, (ctx) => ctx.waitForSignal(name as string));
      await serve("wf");
      await server.execute();
      expect(server.lastCallback().error?.details).toMatch(SIGNAL_CHANNEL_RE);
      expect(server.paths()).toEqual(["/input", "/callback"]);
    });
  });

  describe("replay in completion order", () => {
    const at = new Date().toISOString();
    const completed = (
      seq: number,
      row: Partial<StepRecord> & Pick<StepRecord, "type">,
      batch?: number,
    ): StepRecord => ({
      step_key: { seq },
      workflow_attempt: 0,
      started_at: at,
      completed_at: at,
      ...(batch && { completion_batch: batch }),
      ...row,
    });
    const sleepStep = (seq: number, ms: number, batch: number) =>
      completed(seq, { type: "sleep", input: b64(ms) }, batch);
    const inlineStep = (seq: number, name: string, output: unknown, batch: number) =>
      completed(
        seq,
        { type: "inline", task_name: name, input: b64([]), output: b64([output]) },
        batch,
      );

    async function replay(steps: StepRecord[]): Promise<{ error?: unknown }> {
      server.attempt = 1;
      for (const step of steps) {
        server.steps.set(step.step_key.seq, step);
      }
      return server.execute();
    }

    it("settles a race over two sleeps in the order they completed", async () => {
      flow({ name: "wf" }, async (ctx) => {
        const first = await Promise.race([
          ctx.sleep("1m").then(() => "short"),
          ctx.sleep("2m").then(() => "long"),
        ]);
        return ctx.step(first, () => first);
      });
      await serve("wf");

      // The 2m sleep completed first.
      const { error } = await replay([
        sleepStep(0, 60_000, 2),
        sleepStep(1, 120_000, 1),
        inlineStep(2, "long", "long", 3),
      ]);

      expect(error).toBeUndefined();
      expect(server.output()).toBe("long");
      expect(server.paths()).toEqual(["/input", "/callback"]);
    });

    it("settles a race between two inline steps in the order they finished, live and on replay", async () => {
      let releaseSlow!: () => void;
      const slowGate = new Promise<void>((resolve) => {
        releaseSlow = resolve;
      });
      const slow = vi.fn(async () => {
        await slowGate;
        return "slow";
      });
      flow({ name: "wf" }, (ctx) =>
        Promise.race([ctx.step("slow", slow), ctx.step("fast", () => "fast")]),
      );
      await serve("wf");
      server.beforeInline = (kind, body) => {
        if (kind === "complete" && body.key.seq === 1) {
          releaseSlow();
        }
      };

      await server.execute();
      expect(server.output()).toBe("fast");
      expect(server.steps.get(1)?.completion_batch).toBe(1);
      expect(server.steps.get(0)?.completion_batch).toBe(2);

      server.requests.length = 0;
      const { error } = await server.execute();
      expect(error).toBeUndefined();
      expect(server.output()).toBe("fast");
      expect(server.paths()).toEqual(["/input", "/callback"]);
      expect(slow).toHaveBeenCalledTimes(1);
    });

    it("settles a race between a sleep and a task in the order they completed", async () => {
      const charge = task({ name: "charge" }, () => "charged");
      flow({ name: "wf" }, async (ctx) => {
        const first = await Promise.race([
          ctx.sleep("10m").then(() => "timeout"),
          ctx.invoke(charge),
        ]);
        return ctx.step(first, () => first);
      });
      await serve("wf");

      const { error } = await replay([
        sleepStep(0, 600_000, 2),
        completed(
          1,
          { type: "invoked", task_name: "charge", input: b64([]), output: b64(["charged"]) },
          1,
        ),
        inlineStep(2, "charged", "charged", 3),
      ]);

      expect(error).toBeUndefined();
      expect(server.output()).toBe("charged");
    });

    it("numbers the steps that follow each task in the order the tasks finished", async () => {
      const work = task({ name: "work" }, (_ctx, id: string) => id);
      flow({ name: "wf" }, (ctx) =>
        Promise.all(
          ["a", "b", "c"].map((id) =>
            ctx.invoke(work, [id]).then((r) => ctx.step(`handle-${r}`, () => r)),
          ),
        ),
      );
      await serve("wf");
      // Each /wait finishes one task: c, then b, then a.
      const finishOrder = ["child-2", "child-1", "child-0"];
      server.wait = (childRunId) => {
        if (childRunId !== finishOrder[0]) return { action: "suspending" };
        finishOrder.shift();
        return { action: "done", complete: { output: b64([childRunId]) } };
      };

      expect(await server.execute()).toEqual({ outcome: "completed" });
      const live = server.output();
      const handled = () =>
        [...server.steps.values()].filter((s) => s.type === "inline").map((s) => s.task_name);
      expect(handled()).toEqual(["handle-child-2", "handle-child-1", "handle-child-0"]);
      // Each handle step's completion takes the batch after its task's /wait.
      const waits = server.requests
        .filter((r) => r.path === "/wait")
        .map((r) => r.body.completion_batch);
      expect(waits).toEqual([1, 3, 5]);

      server.requests.length = 0;
      expect(await server.execute()).toEqual({ outcome: "completed" });
      expect(server.output()).toEqual(live);
      expect(server.paths()).toEqual(["/input", "/callback"]);
    });

    it("settles steps a failed /wait completed with the retry's, live and on replay", async () => {
      const work = task({ name: "work" }, (_ctx, id: string) => id);
      const follow = task({ name: "follow" }, (_ctx, id: string) => id);
      // b's branch takes more microtask hops before its next ctx call, so a's
      // branch calls first when both settle together.
      const hops = async (n: number) => {
        for (let i = 0; i < n; i++) await Promise.resolve();
      };
      flow({ name: "wf" }, (ctx) =>
        Promise.all(
          ["a", "b"].map((id) =>
            ctx.invoke(work, [id]).then(async (r) => {
              await hops(id === "b" ? 3 : 0);
              return ctx.invoke(follow, [r]);
            }),
          ),
        ),
      );
      await serve("wf");
      server.wait = (childRunId) => {
        if (childRunId === "child-0") {
          // An earlier /wait completed b, then failed before the SDK saw it.
          // The retry sent the same batch, so a joins b's.
          const b = server.steps.get(1);
          if (b && !b.completed_at) {
            b.completed_at = new Date().toISOString();
            b.output = b64(["b"]);
            b.completion_batch = server.requests.at(-1)?.body.completion_batch;
          }
          return { action: "done", complete: { output: b64(["a"]) } };
        }
        return { action: "done", complete: { output: b64([childRunId]) } };
      };

      expect(await server.execute()).toEqual({ outcome: "completed" });
      const followed = () =>
        [...server.steps.values()]
          .filter((s) => s.task_name === "follow")
          .sort((x, y) => x.step_key.seq - y.step_key.seq)
          .map((s) => unb64(s.input ?? "")[0]);
      expect(followed()).toEqual(["a", "b"]);
      expect(server.steps.get(0)?.completion_batch).toBe(1);
      expect(server.steps.get(1)?.completion_batch).toBe(1);
      const live = server.output();

      server.requests.length = 0;
      expect(await server.execute()).toEqual({ outcome: "completed" });
      expect(server.output()).toEqual(live);
      expect(server.paths()).toEqual(["/input", "/callback"]);
    });
  });

  describe("socket errors", () => {
    describe("failed-step completion over the real socket", () => {
      beforeEach(() => {
        // Exercise all transport attempts, shortening only their backoff.
        const setTimeout = globalThis.setTimeout;
        vi.spyOn(globalThis, "setTimeout").mockImplementation((callback, _ms, ...args) =>
          setTimeout(callback, 0, ...args),
        );
        vi.spyOn(console, "error").mockImplementation(() => {});
        vi.spyOn(console, "warn").mockImplementation(() => {});
      });

      it.each([false, true])(
        "waits for acknowledgement before returning the error (caught=%s)",
        async (caught) => {
          const failing = vi.fn(() => {
            throw new Error("dependency unavailable");
          });
          const fallback = vi.fn(() => "recovered");
          flow({ name: "wf" }, async (ctx) => {
            try {
              return await ctx.step("failing", failing);
            } catch (error) {
              if (!caught || !(error instanceof StepError)) throw error;
              return ctx.step("fallback", fallback);
            }
          });
          await serve("wf");
          server.inject.set("/step-inline/complete", {
            status: 500,
            body: { message: "history unavailable" },
            remaining: 2,
          });
          server.beforeInline = (kind, body) => {
            if (kind === "start" && body.step_key.seq === 1) {
              expect(server.steps.get(0)?.completed_at).toBeDefined();
            }
          };

          const result = await server.execute();
          const completions = server.inline("complete").filter((body) => body.key.seq === 0);
          expect(completions).toHaveLength(3);
          expect(completions).toEqual(new Array(3).fill(completions[0]));
          expect(failing).toHaveBeenCalledTimes(1);
          expect(server.callbacks).toHaveLength(1);
          if (caught) {
            expect(result).toEqual({ outcome: "completed" });
            expect(fallback).toHaveBeenCalledTimes(1);
            expect(server.output()).toBe("recovered");
          } else {
            expect(result.error).toBeInstanceOf(StepError);
            expect(fallback).not.toHaveBeenCalled();
            expect(server.lastCallback().error?.details).toBe(
              "Step 'failing' failed with Error: dependency unavailable",
            );
            expect(server.lastCallback().error?.reason).toBeUndefined();
          }
        },
      );

      it.each([false, true])(
        "ends the attempt after transport retries (callback fails=%s)",
        async (rejectCallback) => {
          const failing = vi.fn(() => {
            throw new Error("dependency unavailable");
          });
          const fallback = vi.fn(() => "recovered");
          flow({ name: "wf" }, async (ctx) => {
            try {
              return await ctx.step("failing", failing);
            } catch {
              return ctx.step("fallback", fallback);
            }
          });
          await serve("wf");
          server.inject.set("/step-inline/complete", {
            status: 500,
            body: { message: "history unavailable" },
            remaining: 25,
          });
          if (rejectCallback) {
            server.inject.set("/callback", {
              status: 500,
              body: { message: "callback unavailable" },
              remaining: 25,
            });
          }

          const result = await server.execute();
          expect(result.error).toBeInstanceOf(UnreportedError);
          expect(failing).toHaveBeenCalledTimes(1);
          expect(fallback).not.toHaveBeenCalled();
          const completions = server.inline("complete");
          expect(completions).toHaveLength(25);
          expect(completions).toEqual(new Array(25).fill(completions[0]));
          expect(server.steps.get(0)?.completed_at).toBeUndefined();
          const callbacks = server.requests.filter((request) => request.path === "/callback");
          expect(callbacks).toHaveLength(rejectCallback ? 25 : 1);
          for (const callback of callbacks) {
            expect(callback.body.error.reason).toBe("system_error");
            expect(callback.body.error.details).toContain("history unavailable");
          }
        },
      );
    });

    it("fails the run on a limit error", async () => {
      flow({ name: "wf" }, (ctx) => ctx.step("big", () => 1));
      await serve("wf");
      server.inject.set("/step-inline/start", {
        status: 422,
        body: { code: "workflow_payload_too_large", message: "too big", limit: 10, value: 11 },
      });
      await server.execute();
      expect(server.lastCallback().error).toMatchObject({
        details: expect.stringMatching(HTTP_422_RE),
        reason: "workflow_payload_too_large",
        limit: 10,
        value: 11,
      });
    });

    it.each([
      ["run_cancelled", { code: "run_cancelled", message: "cancelled" }],
      ["no code", { message: "parent run canceled" }],
    ])("stops without a callback on a 409 with %s", async (_name, body) => {
      flow({ name: "wf" }, (ctx) => ctx.step("step", () => 1));
      await serve("wf");
      server.inject.set("/step-inline/start", { status: 409, body });
      expect(await server.execute()).toEqual({ outcome: "stopped" });
      expect(server.callbacks).toHaveLength(0);
    });

    it.each(["missing_start", "attempt_conflict", "a_code_this_sdk_does_not_know"])(
      "fails the run on a 409 with code %s",
      async (code) => {
        flow({ name: "wf" }, (ctx) => ctx.step("step", () => 1));
        await serve("wf");
        server.inject.set("/step-inline/complete", {
          status: 409,
          body: { code, message: "conflict" },
        });
        await server.execute();
        const error = server.lastCallback().error;
        expect(error?.details).toMatch(HTTP_409_RE);
        expect(error?.details).toContain(code);
      },
    );

    describe("when the socket can't be reached", () => {
      beforeEach(() => {
        // The client's own retries take minutes, so fail the request outright.
        vi.spyOn(UDSClient.prototype, "stepStart").mockRejectedValue(new Error("connect ENOENT"));
        vi.spyOn(console, "error").mockImplementation(() => {});
        vi.spyOn(console, "warn").mockImplementation(() => {});
      });

      it("reports a system error, then exits", async () => {
        flow({ name: "wf" }, (ctx) => ctx.step("step", () => 1));
        await serve("wf");

        const { error } = await server.execute();
        expect(error).toBeInstanceOf(UnreportedError);
        expect(server.callbacks).toEqual([
          { error: { details: "connect ENOENT", reason: "system_error" } },
        ]);
      });

      it("still exits when the callback fails", async () => {
        flow({ name: "wf" }, (ctx) => ctx.step("step", () => 1));
        await serve("wf");
        vi.spyOn(UDSClient.prototype, "sendCallback").mockRejectedValue(
          new Error("HTTP 500: down"),
        );

        const { error } = await server.execute();
        expect(error).toBeInstanceOf(UnreportedError);
        expect(console.warn).toHaveBeenCalled();
      });
    });
  });
});

describe("parseDuration", () => {
  it.each([
    ["500ms", 500],
    ["30s", 30_000],
    ["5m", 300_000],
    ["90m", 5_400_000],
    ["2d", 172_800_000],
    ["0s", 0],
  ])("parses %s", (input, ms) => {
    expect(parseDuration(input)).toBe(ms);
  });

  it.each(["", "5", "1.5h", "2 d", "1w", "-1s", "s", "1h30m"])("rejects %j", (input) => {
    expect(() => parseDuration(input)).toThrow(INVALID_DURATION_RE);
  });
});

describe("toDurationMs", () => {
  it("takes a string, a number of milliseconds or a Temporal.Duration", () => {
    expect(toDurationMs("90m")).toBe(5_400_000);
    expect(toDurationMs(0)).toBe(0);
    expect(toDurationMs(5_400_000)).toBe(5_400_000);
    expect(toDurationMs(temporalDuration(5_400_000))).toBe(5_400_000);
  });

  it("rounds a Temporal.Duration's sub-millisecond part up", () => {
    expect(toDurationMs(temporalDuration(1000.000_001, "PT1.000000001S"))).toBe(1001);
  });

  it.each([-1, 1.5, Number.NaN, Number.POSITIVE_INFINITY])("rejects the number %d", (input) => {
    expect(() => toDurationMs(input)).toThrow(WHOLE_MS_RE);
  });

  it("rejects a Temporal.Duration in weeks, months or years", () => {
    const months = temporalDuration(new RangeError("a starting point is required"), "P1M");
    expect(() => toDurationMs(months)).toThrow(CALENDAR_UNITS_RE);
  });

  it("rejects a negative Temporal.Duration", () => {
    expect(() => toDurationMs(temporalDuration(-1000, "-PT1S"))).toThrow(NEGATIVE_RE);
  });

  it.each([{}, null, new Date()])("rejects %j", (input) => {
    expect(() => toDurationMs(input as any)).toThrow(DURATION_KINDS_RE);
  });
});

describe("FlowContext types", () => {
  it("types ctx.invoke and ctx.step by their target", () => {
    const invoice = task({ name: "typesInvoice" }, (_ctx, id: string, cents: number) => ({
      id,
      cents,
    }));
    const ping = task({ name: "typesPing" }, () => "pong");
    const childFlow = flow({ name: "typesChildFlow" }, async (_ctx, id: string) => id.length);
    function charge(id: string, total: number) {
      return { id, total };
    }

    flow({ name: "typesWf" }, async (ctx) => {
      expectTypeOf(await ctx.invoke(invoice, ["o", 1])).toEqualTypeOf<{
        id: string;
        cents: number;
      }>();
      expectTypeOf(await ctx.invoke(ping)).toEqualTypeOf<string>();
      expectTypeOf(await ctx.invoke(childFlow, ["o"])).toEqualTypeOf<number>();
      // @ts-expect-error wrong argument types for a workflow
      await ctx.invoke(childFlow, [1]);
      expectTypeOf(
        await ctx.step("charge", charge, ["o", 1], { retry: { maxRetries: 1, waitDurationMs: 0 } }),
      ).toEqualTypeOf<{
        id: string;
        total: number;
      }>();
      expectTypeOf(await ctx.step("n", async () => 1)).toEqualTypeOf<number>();

      // @ts-expect-error ctx.invoke takes no options at GA
      await ctx.invoke(invoice, ["o", 1], { retry: { maxRetries: 1, waitDurationMs: 0 } });
      // @ts-expect-error wrong argument types
      await ctx.step("charge", charge, [1, "o"]);
      // @ts-expect-error a task's arguments go in an array
      await ctx.invoke(invoice, "o", 1);
      // @ts-expect-error ctx.invoke takes a task, not a function
      await ctx.invoke(charge, ["o", 1]);
      // @ts-expect-error ctx.step takes the step's name first
      await ctx.step(charge, ["o", 1]);
      // @ts-expect-error ctx.step takes a function, not a task
      await ctx.step("invoice", invoice, ["o", 1]);
      // @ts-expect-error not a duration
      await ctx.sleep("soon");
      await ctx.sleep("90m");
      // @ts-expect-error one unit only
      await ctx.sleep("1h30m");
      // @ts-expect-error a whole number only
      await ctx.sleep("1.5h");
      // @ts-expect-error no exponents
      await ctx.sleep("1e3s");
      await ctx.sleep(90_000);
      expectTypeOf(await ctx.waitForSignal("s")).toEqualTypeOf<unknown>();
      expectTypeOf(await ctx.waitForSignal<{ ok: boolean }>("s")).toEqualTypeOf<{ ok: boolean }>();
      // @ts-expect-error not a duration
      await ctx.sleep({ hours: 1 });
    });

    // Type checks only: these are never called.
    const retry = { maxRetries: 1, waitDurationMs: 0 };
    const taskOptions: RegisterTaskOptions = { name: "typesTaskOptions", retry };
    const _registrations = [
      // @ts-expect-error workflows take no retry policy
      () => flow({ name: "typesRetry", retry }, () => 1),
      // @ts-expect-error task options may carry a retry policy, so they aren't workflow options
      () => flow(taskOptions, () => 1),
    ];
  });
});
