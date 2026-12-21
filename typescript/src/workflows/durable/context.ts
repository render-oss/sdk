import { AsyncLocalStorage } from "node:async_hooks";
import { createHash } from "node:crypto";
import { RenderError } from "../../errors.js";
import {
  canonicalJson,
  decodeArgs,
  encodeArgs,
  encodeOutput,
  Serializer,
  stepPayload,
} from "../encoding.js";
import { TaskRegistry } from "../registry.js";
import type {
  FlowContext,
  FlowDefinition,
  FlowRunMetadata,
  GetInputResponse,
  Payload,
  Retry,
  SleepDuration,
  StepAttemptRecord,
  StepKey,
  StepOptions,
  StepOutcome,
  StepRecord,
  TaskDefinition,
  WireStepError,
} from "../types.js";
import type { UDSClient } from "../uds.js";
import { type Attempt, never } from "./attempt.js";
import { describeDuration, MAX_SLEEP_MS, MIN_SLEEP_MS, toDurationMs } from "./duration.js";
import { DeterminismError, FlowFailedError, StepError } from "./errors.js";
import type { FlowScheduler, Planned } from "./scheduler.js";
import type { StepStarter } from "./start.js";
import { AwaitablePromise, type RecordInline, type Resolved, settlementOf } from "./wait.js";

type StepType = "inline" | "invoked" | "sleep" | "signal";

const STEP_TYPES = new Set<string>(["inline", "invoked", "sleep", "signal"]);
const DEFAULT_BACKOFF_SCALING = 1.5;
const DESCRIPTION_LIMIT = 500;
// Stands in for a recorded step's input in error messages when renderd sent none.
const MISSING_INPUT = "<missing recorded input>";
// The channel names renderd and the REST signal call accept.
const SIGNAL_CHANNEL_RE = /^[A-Za-z0-9 ._-]{1,128}$/;

/** A recorded outcome: an output, or an error to rethrow. */
interface Outcome {
  output?: string;
  output_serializer?: number;
  error?: WireStepError;
}

/** The failed attempt that ends an inline step. */
interface FinalAttempt {
  attempt: number;
  startedAt: string;
  endedAt: string;
  error: WireStepError;
}

/** A completed step settles at the point the live run settled it: its recorded batch. */
function replayed(recorded: StepRecord): Planned {
  if (recorded.completion_batch === undefined) {
    throw new FlowFailedError(
      `Step ${recorded.step_key.seq} completed without a recorded completion batch, so it can't be replayed in order`,
    );
  }
  return { replayed: true };
}

function jsonPayload(data: string): Payload {
  return data ? { serializer: Serializer.JSON, data } : { serializer: Serializer.JSON };
}

/**
 * Encode a step error as a JSON payload. Keys are sorted, so a recorded
 * attempt sent again as the final attempt encodes to the same bytes.
 */
function errorPayload(error: WireStepError): Payload {
  return jsonPayload(Buffer.from(canonicalJson(error)).toString("base64"));
}

function delay(ms: number): Promise<void> {
  return ms > 0 ? new Promise((resolve) => setTimeout(resolve, ms)) : Promise.resolve();
}

function backoffMs(retry: Retry | undefined, failedAttempt: number): number {
  if (!retry) {
    return 0;
  }
  return retry.waitDurationMs * (retry.backoffScaling ?? DEFAULT_BACKOFF_SCALING) ** failedAttempt;
}

/** Give a step its own copy of its arguments, so it can't mutate the workflow's. */
function isolate(args: unknown[]): unknown[] {
  try {
    return structuredClone(args);
  } catch {
    return args;
  }
}

function isTaskDefinition(target: unknown): target is TaskDefinition & { flow?: boolean } {
  return (
    typeof target === "object" &&
    target !== null &&
    typeof (target as TaskDefinition).name === "string" &&
    typeof (target as TaskDefinition).func === "function"
  );
}

/** A readable form of a call for error messages. Truncated, so never compare it. */
function describeCall(type: StepType | string, name: string, inputJson: string): string {
  const call =
    type === "sleep" ? `sleep(${inputJson}ms)` : `${type} ${name}(${inputJson.slice(1, -1)})`;
  return call.length > DESCRIPTION_LIMIT ? `${call.slice(0, DESCRIPTION_LIMIT)}…` : call;
}

/**
 * What replay compares: a hash of the step's name and its full canonical
 * input. The name is JSON-encoded so the boundary between the two parts is
 * unambiguous.
 */
function inputHash(name: string, inputJson: string): string {
  return createHash("sha256").update(JSON.stringify(name)).update(inputJson).digest("hex");
}

export class DurableFlowContext implements FlowContext {
  readonly metadata: FlowRunMetadata;

  private readonly steps = new Map<number, StepRecord>();
  private readonly attempts = new Map<number, StepAttemptRecord[]>();
  /** Identifies this run's step history. renderd checks it on each completion. */
  private readonly sessionId: string;
  private nextSeq = 0;
  /** The name of the inline step whose function is running, inside that function. */
  private readonly runningStep = new AsyncLocalStorage<string>();

  constructor(
    private readonly udsClient: UDSClient,
    input: GetInputResponse,
    private readonly attempt: Attempt,
    private readonly scheduler: FlowScheduler,
    private readonly starter: StepStarter,
  ) {
    this.sessionId = input.task_run_id ?? "";
    this.metadata = {
      flowRunId: this.sessionId,
      // A top-level workflow is its own root; the server may leave the root empty.
      rootFlowRunId: input.root_task_run_id || this.sessionId,
      parentFlowRunId: input.parent_task_run_id || undefined,
    };
    for (const step of input.history?.steps ?? []) {
      this.steps.set(step.step_key.seq, step);
    }
    for (const attempt of input.history?.step_attempts ?? []) {
      const list = this.attempts.get(attempt.step_key.seq) ?? [];
      list.push(attempt);
      this.attempts.set(attempt.step_key.seq, list);
    }
  }

  invoke(
    task: TaskDefinition<any[], any> | FlowDefinition<any[], any>,
    args?: unknown[],
  ): Promise<any> {
    const halted = this.guardStep();
    if (halted) {
      return halted;
    }
    if (!isTaskDefinition(task)) {
      throw new RenderError(
        typeof task === "function"
          ? "ctx.invoke takes a registered task or flow; use ctx.step to run a function"
          : "ctx.invoke takes a registered task or flow",
      );
    }
    // A workflow target runs as a child workflow; it goes through the same
    // invoked step as a task, so replay matches it on name and arguments too.
    const registry = TaskRegistry.getInstance();
    if (task.flow ? !registry.getFlow(task.name) : !registry.has(task.name)) {
      throw new RenderError(`${task.flow ? "Workflow" : "Task"} '${task.name}' is not registered`);
    }
    const taskArgs = args ?? [];
    if (!Array.isArray(taskArgs)) {
      throw new RenderError(
        `ctx.invoke(${task.name}, ...): pass the task's arguments as an array, such as [a, b]`,
      );
    }
    const ref = this.takeSeq();
    const name = task.name;
    return this.addWaitableStep(ref, () => this.planInvoked(ref, name, taskArgs));
  }

  sleep(duration: SleepDuration): Promise<void> {
    const halted = this.guardStep();
    if (halted) {
      return halted;
    }
    const durationMs = toDurationMs(duration);
    if (durationMs < MIN_SLEEP_MS) {
      throw new RenderError(
        `ctx.sleep(${describeDuration(duration)}): a workflow must sleep for at least 5 seconds`,
      );
    }
    if (durationMs > MAX_SLEEP_MS) {
      throw new RenderError(
        `ctx.sleep(${describeDuration(duration)}): a workflow can sleep for at most 30 days`,
      );
    }
    const ref = this.takeSeq();
    return this.addWaitableStep(ref, () => this.planSleep(ref, durationMs));
  }

  waitForSignal(channelName: string): Promise<any> {
    const halted = this.guardStep();
    if (halted) {
      return halted;
    }
    if (typeof channelName !== "string" || !SIGNAL_CHANNEL_RE.test(channelName)) {
      throw new RenderError(
        "ctx.waitForSignal needs a channelName of 1 to 128 letters, digits, spaces, '.', '_' or '-'",
      );
    }
    const ref = this.takeSeq();
    return this.addWaitableStep(ref, () => this.planSignal(ref, channelName));
  }

  step(
    name: string,
    fn: (...args: any[]) => unknown,
    argsOrOptions?: unknown[] | StepOptions,
    options?: StepOptions,
  ): Promise<any> {
    const halted = this.guardStep();
    if (halted) {
      return halted;
    }
    if (typeof name !== "string") {
      throw new RenderError(
        `ctx.step takes the step's name first, such as ctx.step("charge", charge, [orderId])`,
      );
    }
    if (!name) {
      throw new RenderError("ctx.step needs a non-empty step name");
    }
    if (isTaskDefinition(fn)) {
      throw new RenderError(
        fn.flow
          ? `ctx.step(${name}, ${fn.name}): ${fn.name} is a workflow; use ctx.invoke to run it as a child workflow`
          : `ctx.step(${name}, ${fn.name}): ${fn.name} is a registered task; use ctx.invoke to run it`,
      );
    }
    if (typeof fn !== "function") {
      throw new RenderError(`ctx.step(${name}, ...) takes a function`);
    }
    // The options come third when the function takes no arguments.
    const args = Array.isArray(argsOrOptions) ? argsOrOptions : [];
    const stepOptions = Array.isArray(argsOrOptions) ? options : argsOrOptions;
    const ref = this.takeSeq();
    return this.addWaitableStep(ref, () =>
      this.planInline(ref, name, fn, args, stepOptions?.retry),
    );
  }

  /**
   * Check that a ctx call may start a step. Throws if the run failed or the
   * call is nested in a step; returns a promise that never settles if the
   * attempt already stopped. Runs before a call checks its own arguments, so
   * a bad argument can't escape these.
   */
  private guardStep(): Promise<never> | undefined {
    const halt = this.attempt.halt;
    if (halt?.kind === "failed") {
      throw halt.error;
    }
    if (halt) {
      return never();
    }
    // Fails the run, even if the workflow or an enclosing step catches it.
    const outerStep = this.runningStep.getStore();
    if (outerStep !== undefined) {
      const error = new FlowFailedError(
        `ctx.step can't be called within a step: step "${outerStep}" made a ctx call from its function. ` +
          "Make ctx calls from the workflow function instead.",
      );
      this.attempt.setHalt({ kind: "failed", error });
      throw error;
    }
    return undefined;
  }

  private addWaitableStep(ref: StepKey, plan: () => Planned): Promise<any> {
    let planned: Planned;
    try {
      planned = plan();
    } catch (error) {
      return new AwaitablePromise(this.attempt.handleError(error));
    }
    return this.scheduler.addWaitableStep(ref.seq, planned);
  }

  private takeSeq(): StepKey {
    return { seq: this.nextSeq++ };
  }

  private planInvoked(ref: StepKey, taskName: string, args: unknown[]): Planned {
    try {
      encodeArgs(args);
    } catch (error) {
      throw new FlowFailedError(
        `Arguments for task "${taskName}" can't be encoded: ${error instanceof Error ? error.message : String(error)}`,
      );
    }
    const recorded = this.match(ref, "invoked", taskName, args);
    if (!recorded) {
      return { start: this.starter.invoke(ref, taskName, args) };
    }
    if (recorded.completed_at) {
      return replayed(recorded);
    }
    return { target: ref };
  }

  private planSleep(ref: StepKey, durationMs: number): Planned {
    const recorded = this.match(ref, "sleep", "", durationMs);
    if (recorded?.completed_at) {
      return replayed(recorded);
    }
    return { start: this.starter.sleep(ref, durationMs) };
  }

  private planSignal(ref: StepKey, channelName: string): Planned {
    const recorded = this.match(ref, "signal", channelName, []);
    if (!recorded) {
      return { start: this.starter.signal(ref, channelName) };
    }
    if (recorded.completed_at) {
      return replayed(recorded);
    }
    // Like an invoked step: a recorded open signal is already registered, so only wait on it.
    return { target: ref };
  }

  private planInline(
    ref: StepKey,
    name: string,
    fn: (...args: unknown[]) => unknown,
    args: unknown[],
    retry: Retry | undefined,
  ): Planned {
    let input: string;
    try {
      input = encodeArgs(args);
    } catch (error) {
      throw new FlowFailedError(
        `Arguments for step "${name}" can't be encoded: ${error instanceof Error ? error.message : String(error)}`,
      );
    }
    const recorded = this.match(ref, "inline", name, args);
    if (recorded?.completed_at) {
      return replayed(recorded);
    }
    return { start: () => this.startInline(ref, name, fn, args, input, recorded, retry) };
  }

  /** Record the step's start, then run it here. */
  private async startInline(
    ref: StepKey,
    name: string,
    fn: (...args: unknown[]) => unknown,
    args: unknown[],
    input: string,
    recorded: StepRecord | undefined,
    retry: Retry | undefined,
  ): Promise<Resolved> {
    if (!recorded) {
      const payload = stepPayload(input);
      const started = await this.udsClient.stepStart({
        step_key: ref,
        task_name: name,
        input: payload.data,
        input_serializer: payload.serializer,
        input_size: payload.size,
        started_at: new Date().toISOString(),
      });
      if (!started.applied && started.step) {
        this.check(ref, started.step, "inline", name, args);
        const step = started.step;
        if (step.completed_at) {
          return { running: Promise.resolve(async () => settlementOf(step, name)) };
        }
      }
    }
    return { running: this.runInline(ref, name, fn, args, recorded, retry) };
  }

  /** Run the step, and return how to record its outcome. */
  private async runInline(
    ref: StepKey,
    name: string,
    fn: (...args: unknown[]) => unknown,
    args: unknown[],
    recorded: StepRecord | undefined,
    retry: Retry | undefined,
  ): Promise<RecordInline> {
    // Failed attempts from earlier workflow attempts count toward the limit.
    // An open step with no failures lost its first attempt to a crash, so
    // count that attempt too.
    const failures = recorded ? (this.attempts.get(ref.seq) ?? []) : [];
    let attempt = recorded ? Math.max(failures.length, 1) : 0;

    const maxAttempts = (retry?.maxRetries ?? 0) + 1;
    const lastFailure = failures.at(-1);
    if (attempt >= maxAttempts) {
      return this.failResumedPastRetries(ref, name, attempt, maxAttempts - 1, lastFailure?.error);
    }
    if (lastFailure) {
      // Wait out only what's left of the backoff after the last failure.
      const elapsed = Date.now() - Date.parse(lastFailure.ended_at);
      await delay(backoffMs(retry, attempt - 1) - elapsed);
    }

    // Once the attempt has stopped, such as from a ctx call inside the step,
    // the step runs and records nothing more, even if its function caught the error.
    while (true) {
      if (this.attempt.halt) {
        return never();
      }
      const startedAt = new Date().toISOString();
      let value: unknown;
      try {
        value = await this.runningStep.run(name, () => fn(...isolate(args)));
        if (this.attempt.halt) {
          return never();
        }
      } catch (error) {
        if (this.attempt.halt) {
          return never();
        }
        const wireError = StepError.serialize(error);
        if (attempt + 1 >= maxAttempts) {
          return this.failInline(ref, name, {
            attempt,
            startedAt,
            endedAt: new Date().toISOString(),
            error: wireError,
          });
        }
        const retryAt = Date.now() + backoffMs(retry, attempt);
        // applied: false means this attempt number is already recorded;
        // either way the next attempt takes the next number.
        await this.udsClient.stepAttempt({
          step_key: ref,
          attempt,
          error: wireError,
          started_at: startedAt,
          retry_at: new Date(retryAt).toISOString(),
        });
        await delay(retryAt - Date.now());
        attempt++;
        continue;
      }

      let output: string;
      try {
        output = encodeOutput(value, { strict: true });
      } catch (error) {
        // Not retried: another attempt would repeat the step's side effects
        // and return a value that still can't be encoded.
        return this.failInline(ref, name, {
          attempt,
          startedAt,
          endedAt: new Date().toISOString(),
          error: StepError.serialize(error),
        });
      }
      const payload = stepPayload(output);
      return this.completeInline(
        ref,
        name,
        { completed_at: new Date().toISOString(), output: payload },
        { output: payload.data, output_serializer: payload.serializer },
      );
    }
  }

  /**
   * Fail the run when a crash cut off a step's last attempt. Complete the step
   * at a new attempt number, with its last recorded error or else the run's
   * error, so later replays don't rerun it.
   */
  private failResumedPastRetries(
    ref: StepKey,
    name: string,
    attempt: number,
    maxRetries: number,
    lastError?: WireStepError,
  ): RecordInline {
    const error = new FlowFailedError(
      `ctx.step(${name}) resumed at attempt ${attempt}, past its ${maxRetries} retries`,
    );
    const now = new Date().toISOString();
    const record = this.failInline(ref, name, {
      attempt,
      startedAt: now,
      endedAt: now,
      error: lastError ?? StepError.serialize(error),
    });
    // The step's own failure would be catchable by the flow; fail the run instead.
    return async (batch) => {
      await record(batch);
      throw error;
    };
  }

  private failInline(ref: StepKey, name: string, final: FinalAttempt): RecordInline {
    return this.completeInline(
      ref,
      name,
      {
        completed_at: final.endedAt,
        final_attempt: {
          session_id: this.sessionId,
          key: ref,
          attempt: final.attempt,
          started_at: final.startedAt,
          ended_at: final.endedAt,
          error: errorPayload(final.error),
        },
      },
      { error: final.error },
    );
  }

  /**
   * Record a step's outcome. result is what a replay will see for it. A first
   * run goes through the same encoding, so it sees exactly what a replay would.
   */
  private completeInline(
    ref: StepKey,
    name: string,
    outcome: StepOutcome,
    result: Outcome,
  ): RecordInline {
    return async (batch) => {
      const completed = await this.udsClient.stepComplete({
        session_id: this.sessionId,
        key: ref,
        outcome,
        completion_batch: batch,
      });
      // A losing write adopts the outcome that won.
      return settlementOf(
        !completed.applied && completed.outcome ? completed.outcome : result,
        name,
      );
    };
  }

  /** The recorded step for this call, after checking that it matches. */
  private match(
    ref: StepKey,
    type: StepType,
    name: string,
    input: unknown[] | number,
  ): StepRecord | undefined {
    const recorded = this.steps.get(ref.seq);
    if (recorded) {
      this.check(ref, recorded, type, name, input);
    }
    return recorded;
  }

  private check(
    ref: StepKey,
    recorded: StepRecord,
    type: StepType,
    name: string,
    input: unknown[] | number,
  ): void {
    const diverged = (
      kind: "input_hash" | "type" | "unknown_type",
      expected: string,
      actual: string,
    ) =>
      new DeterminismError({
        step_key: ref,
        // A step's workflow attempt is 0 until it completes, so an open step
        // reports its latest recorded attempt's, when it has one.
        workflow_attempt: recorded.completed_at
          ? recorded.workflow_attempt
          : this.attempts.get(ref.seq)?.at(-1)?.workflow_attempt,
        kind,
        expected,
        actual,
      });

    const actualJson = canonicalJson(input);
    const actual = describeCall(type, name, actualJson);
    if (!STEP_TYPES.has(recorded.type)) {
      throw diverged("unknown_type", `a step of type ${recorded.type}`, actual);
    }

    // A missing recorded input can't be compared, so only the name is checked.
    // A signal step's name is its channel.
    const recordedName =
      (recorded.type === "signal" ? recorded.signal_channel : recorded.task_name) ?? "";
    // A signal step takes no input, so renderd records none.
    const recordedJson = recorded.input
      ? canonicalJson(decodeArgs(recorded.input, recorded.input_serializer))
      : recorded.type === "signal"
        ? "[]"
        : undefined;
    // Describe a missing input as missing, not as the new call's input.
    const missing = recorded.type === "sleep" ? MISSING_INPUT : `[${MISSING_INPUT}]`;
    const expected = describeCall(recorded.type, recordedName, recordedJson ?? missing);
    if (recorded.type !== type) {
      throw diverged("type", expected, actual);
    }
    if (inputHash(recordedName, recordedJson ?? actualJson) !== inputHash(name, actualJson)) {
      throw diverged("input_hash", expected, actual);
    }
  }
}
