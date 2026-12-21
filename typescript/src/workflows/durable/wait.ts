import { decodeOutput } from "../encoding.js";
import type { StepKey, WaitTargetsResponse, WireStepError } from "../types.js";
import type { UDSClient } from "../uds.js";
import { StepError } from "./errors.js";

/** The key of a step the workflow waits on. The server derives the step's channel. */
export type WaitTarget = StepKey;

export type Settlement = { value: unknown } | { error: unknown };

/** A first run settles through the same decoding a replay uses, so both see the same value. */
export function settlementOf(
  outcome: { output?: string; output_serializer?: number; error?: WireStepError },
  name?: string,
): Settlement {
  return outcome.error
    ? { error: new StepError(outcome.error, name) }
    : { value: decodeOutput(outcome.output, outcome.output_serializer) };
}

/** Records a finished inline step in a completion batch, and returns what it settles with. */
export type RecordInline = (batch: number) => Promise<Settlement>;

export type Resolved =
  | { target: WaitTarget }
  /** An inline step running here. It settles once the flow is blocked and it's recorded. */
  | { running: Promise<RecordInline> };

export interface FinishedStep {
  seq: number;
  finished: Settlement;
}

/** `finished` settles together, in seq order. */
export type WaitResult = { action: "done"; finished: FinishedStep[] } | { action: "suspending" };

/** `batch` is recorded on each step the wait completes, as its completion_batch. */
export type WaitForBatch = (targets: WaitTarget[], batch: number) => Promise<WaitResult>;

export function waitForAnyOnSocket(client: UDSClient): WaitForBatch {
  return async (targets, batch) =>
    waitResultFrom(
      await client.wait({
        targets: targets.map((step_key) => ({ step_key })),
        completion_batch: batch,
      }),
    );
}

/** The response lists results in request order, which is seq order. */
export function waitResultFrom(response: WaitTargetsResponse): WaitResult {
  if (response.action === "suspending") {
    return { action: "suspending" };
  }
  const finished: FinishedStep[] = [];
  for (const result of response.results) {
    if (result.resolved) {
      finished.push({ seq: result.step_key.seq, finished: settlementOf(result.result ?? {}) });
    }
  }
  return { action: "done", finished };
}

/** A promise that records whether anything has awaited it. */
export class AwaitablePromise<T> implements Promise<T> {
  readonly [Symbol.toStringTag] = "Promise";
  awaited = false;

  constructor(private readonly inner: Promise<T>) {
    // A rejection nobody awaits isn't an unhandled rejection.
    inner.catch(() => {});
  }

  // biome-ignore lint/suspicious/noThenProperty: a promise that tracks its awaits has to be thenable
  then<TResult1 = T, TResult2 = never>(
    onfulfilled?: ((value: T) => TResult1 | PromiseLike<TResult1>) | null,
    onrejected?: ((reason: unknown) => TResult2 | PromiseLike<TResult2>) | null,
  ): Promise<TResult1 | TResult2> {
    this.awaited = true;
    return this.inner.then(onfulfilled, onrejected);
  }

  catch<TResult = never>(
    onrejected?: ((reason: unknown) => TResult | PromiseLike<TResult>) | null,
  ): Promise<T | TResult> {
    return this.then(undefined, onrejected);
  }

  finally(onfinally?: (() => void) | null): Promise<T> {
    this.awaited = true;
    return this.inner.finally(onfinally);
  }
}

export interface WaitableStep {
  /** Unset until the step's start is answered. */
  target?: WaitTarget;
  awaited: boolean;
}

/** The targets of the awaited steps, in seq order. */
export function blockedOn(steps: Iterable<WaitableStep>): WaitTarget[] {
  const targets: WaitTarget[] = [];
  for (const step of steps) {
    if (step.awaited && step.target) {
      targets.push(step.target);
    }
  }
  return targets.sort((a, b) => a.seq - b.seq);
}
