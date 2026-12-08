import { type Attempt, type FlowHalt, never } from "./attempt.js";
import type { RecordedBatches } from "./batches.js";
import { FlowFailedError } from "./errors.js";
import {
  AwaitablePromise,
  blockedOn,
  type FinishedStep,
  type RecordInline,
  type Resolved,
  type Settlement,
  type WaitableStep,
  type WaitForBatch,
  type WaitResult,
} from "./wait.js";

export type Planned =
  | Resolved
  | { start: () => Promise<Resolved> }
  /** A step history completed. It settles only from its recorded batch. */
  | { replayed: true };

export type RunOutcome =
  | { kind: "returned"; value: unknown }
  | { kind: "threw"; error: unknown }
  | { kind: "halted"; halt: FlowHalt };

interface WaitableEntry extends WaitableStep {
  settle(settlement: Settlement): void;
}

function ignore(): void {}

/**
 * FlowScheduler is in charge of managing the execution of workflow steps. It hooks
 * into node's event loop to manage waits for workflow steps. It tracks:
 *  - In-flight steps that are currently running in process
 *  - Waitable steps that the workflow is awaiting
 *
 * As steps start they're added to these lists. The component only stops the
 * flow to wait for the completion of waitable steps when it is blocked and there
 * is no more useful work it can do.
 *
 * Once blocked it waits on all the steps the flow is awaiting. If any of them are complete
 * it resolves those steps and continues. If none are complete, it respects the
 * suspend action.
 */
export class FlowScheduler {
  /** A list of steps that the flow is currently awaiting */
  private readonly waitableSteps = new Map<number, WaitableEntry>();
  /** Starts; the flow isn't blocked while any are running. */
  private readonly inFlight = new Set<Promise<void>>();
  /** Inline steps whose functions are running. */
  private readonly running = new Set<Promise<void>>();
  /** Inline steps that finished running and wait to be recorded, by seq. */
  private readonly finished = new Map<number, RecordInline>();
  /** Batches history recorded that a replay hasn't settled yet. */
  private readonly replay: FinishedStep[][];
  private nextBatch: number;

  constructor(
    private readonly attempt: Attempt,
    private readonly waitOnSocket: WaitForBatch,
    recorded: RecordedBatches = { batches: [], next: 1 },
  ) {
    this.replay = [...recorded.batches];
    this.nextBatch = recorded.next;
  }

  async run(flow: () => unknown): Promise<RunOutcome> {
    let settled: RunOutcome | undefined;
    Promise.resolve()
      .then(flow)
      .then(
        (value) => {
          settled = { kind: "returned", value };
        },
        (error: unknown) => {
          settled = { kind: "threw", error };
        },
      );

    while (true) {
      // Waits until there are no more in-flight steps or the flow is halted.
      await Promise.race([this.untilBlocked(), this.attempt.halted]);
      // A halt wins even if user code caught its error and carried on.
      const halt = this.attempt.halt;
      if (halt) {
        return { kind: "halted", halt };
      }
      // Don't finish while an inline step is running or unrecorded.
      if (settled && this.running.size === 0 && this.finished.size === 0) {
        return settled;
      }
      await Promise.race([this.settleNextBatch(), this.attempt.halted]);
    }
  }

  /**
   * Entry point for recording a waitable step.
   *  - Starts the step if it hasn't been started yet
   *  - Settles a step history completed from its recorded batch
   *  - Waits on a step that's already running
   *
   * In all cases the returned promise is settled once the step has either completed or failed.
   * It also adds the step to the list of waitable steps being tracked by the scheduler.
   */
  addWaitableStep(seq: number, planned: Planned): Promise<any> {
    let resolve!: (value: unknown) => void;
    let reject!: (error: unknown) => void;
    const promise = new AwaitablePromise(
      new Promise<unknown>((res, rej) => {
        resolve = res;
        reject = rej;
      }),
    );
    const entry: WaitableEntry = {
      get awaited() {
        return promise.awaited;
      },
      settle: (settlement) => {
        this.waitableSteps.delete(seq);
        if ("error" in settlement) {
          reject(settlement.error);
        } else {
          resolve(settlement.value);
        }
      },
    };
    this.waitableSteps.set(seq, entry);

    if ("start" in planned) {
      this.sendStart(seq, planned.start, entry);
    } else if (!("replayed" in planned)) {
      this.apply(seq, entry, planned);
    }
    return promise;
  }

  trackInFlight(work: Promise<unknown>): void {
    const tracked: Promise<void> = work
      .then(ignore, ignore)
      .finally(() => this.inFlight.delete(tracked));
    this.inFlight.add(tracked);
  }

  private sendStart(seq: number, start: () => Promise<Resolved>, entry: WaitableEntry): void {
    const sent = this.startNow(seq, start, entry).catch((error) => this.attempt.handleError(error));
    this.trackInFlight(sent);
  }

  private trackRunning(seq: number, record: Promise<RecordInline>): void {
    // Add the running inline step to the set of currently running steps.
    // And set up a resolver so that once the inline step finishes, it is
    // removed from the running set and added to the finished set if successful.
    const running: Promise<void> = record
      .then(
        (record) => {
          // We don't settle the entry here because we need to ensure
          // we complete each step with a deterministic batch number.
          // Instead we settle it when we're blocked and ready to
          // settle the next batch of steps.
          this.finished.set(seq, record);
        },
        (error) => this.attempt.handleError(error),
      )
      .catch(ignore)
      .finally(() => this.running.delete(running));
    this.running.add(running);
  }

  private async startNow(
    seq: number,
    start: () => Promise<Resolved>,
    entry: WaitableEntry,
  ): Promise<void> {
    if (this.attempt.halt) {
      return never();
    }
    this.apply(seq, entry, await start());
  }

  private apply(seq: number, entry: WaitableEntry, resolved: Resolved): void {
    if ("running" in resolved) {
      this.trackRunning(seq, resolved.running);
    } else {
      entry.target = resolved.target;
    }
  }

  /**
   * Settles once nothing is in flight and the workflow's microtasks have
   * drained, which setImmediate guarantees.
   */
  private async untilBlocked(): Promise<void> {
    while (true) {
      await new Promise<void>((resolve) => setImmediate(resolve));
      if (this.inFlight.size === 0) {
        return;
      }
      await Promise.all(this.inFlight);
    }
  }

  /**
   * Once the flow is blocked, settle the next batch of steps
   *  1. the next batch of results from the history
   *  2. inline steps that have finished, recorded as the next batch;
   *  3. nothing yet, if inline steps are running: wait for the first to finish;
   *  4. the awaited steps that /wait finishes, as the next batch.
   */
  private async settleNextBatch(): Promise<void> {
    // Check if there is a replayed batch to settle first.
    const replayed = this.replay.shift();
    if (replayed) {
      return this.settle(replayed);
    }

    // Settle any finished inline steps before checking running steps.
    if (this.finished.size > 0) {
      return this.settleNewBatch(() => this.recordInline());
    }

    // If there are running inline steps, wait for the first to finish before settling the next batch.
    if (this.running.size > 0) {
      await Promise.race(this.running);
      return;
    }

    const targets = blockedOn(this.waitableSteps.values());
    if (targets.length === 0) {
      return this.attempt.stop({
        kind: "failed",
        error: new FlowFailedError(
          "The workflow is waiting on something other than a ctx call, such as a timer or a " +
            "request made outside a step. Await only ctx calls in workflow code.",
        ),
      });
    }
    // Settle the next batch of steps that are being waited on.
    return this.settleNewBatch(() => this.waitOnSocket(targets, this.nextBatch));
  }

  /** Settle the steps a new batch finishes, and number the next batch after it. */
  private async settleNewBatch(finish: () => Promise<WaitResult>): Promise<void> {
    let result: WaitResult;
    try {
      result = await finish();
    } catch (error) {
      return this.attempt.handleError(error);
    }
    if (result.action === "suspending") {
      return this.attempt.stop({ kind: "suspended" });
    }
    this.nextBatch++;
    this.settle(result.finished);
  }

  /** Record every finished inline step in the next batch. */
  private async recordInline(): Promise<WaitResult> {
    const recording = [...this.finished].map(async ([seq, record]) => ({
      seq,
      finished: await record(this.nextBatch),
    }));
    this.finished.clear();
    const finished = await Promise.all(recording);
    // Sort the finished steps by their sequence number to maintain deterministic order.
    return { action: "done", finished: finished.sort((a, b) => a.seq - b.seq) };
  }

  private settle(finished: FinishedStep[]): void {
    for (const step of finished) {
      this.waitableSteps.get(step.seq)?.settle(step.finished);
    }
  }
}
