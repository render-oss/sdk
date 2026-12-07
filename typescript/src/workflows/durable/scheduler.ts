import { type Attempt, type FlowHalt, never } from "./attempt.js";
import { FlowFailedError } from "./errors.js";
import {
  AwaitablePromise,
  blockedOn,
  type Resolved,
  type Settlement,
  type WaitableStep,
  type WaitForAny,
  type WaitResult,
} from "./wait.js";

export type Planned = Resolved | { start: () => Promise<Resolved> };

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
  /** Starts and inline steps; the flow isn't blocked while any are running. */
  private readonly inFlight = new Set<Promise<void>>();

  constructor(
    private readonly attempt: Attempt,
    private readonly waitForAny: WaitForAny,
  ) {}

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
      if (settled) {
        return settled;
      }
      // Calls the provided waitForAny function determine if any awaited steps are complete
      // or if the flow should suspend.
      await Promise.race([this.waitWhileBlocked(), this.attempt.halted]);
    }
  }

  /**
   * Entry point for recording a waitable step.
   *  - Starts the step if it hasn't been started yet
   *  - Returns a settled promise if the step has already completed
   *  - Returns a promise that will settle if the step is already running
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
      this.sendStart(planned.start, entry);
    } else {
      this.apply(entry, planned);
    }
    return promise;
  }

  trackInFlight(work: Promise<unknown>): void {
    const tracked: Promise<void> = work
      .then(ignore, ignore)
      .finally(() => this.inFlight.delete(tracked));
    this.inFlight.add(tracked);
  }

  private sendStart(start: () => Promise<Resolved>, entry: WaitableEntry): void {
    const sent = this.startNow(start, entry).catch((error) => this.attempt.handleError(error));
    this.trackInFlight(sent);
  }

  private async startNow(start: () => Promise<Resolved>, entry: WaitableEntry): Promise<void> {
    if (this.attempt.halt) {
      return never();
    }
    this.apply(entry, await start());
  }

  private apply(entry: WaitableEntry, resolved: Resolved): void {
    if ("finished" in resolved) {
      entry.settle(resolved.finished);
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

  private async waitWhileBlocked(): Promise<void> {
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

    let result: WaitResult;
    try {
      result = await this.waitForAny(targets);
    } catch (error) {
      return this.attempt.handleError(error);
    }
    if (result.action === "suspending") {
      return this.attempt.stop({ kind: "suspended" });
    }
    for (const step of result.finished) {
      this.waitableSteps.get(step.seq)?.settle(step.finished);
    }
  }
}
