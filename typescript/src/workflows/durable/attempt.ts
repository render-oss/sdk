import { RenderError } from "../../errors.js";
import type { TaskErrorBody } from "../types.js";
import { SocketHttpError } from "../uds.js";
import { DeterminismError, FlowFailedError, StepError, WorkflowLimitError } from "./errors.js";

/** Why a workflow attempt stopped before its function settled. */
export type FlowHalt =
  /** Suspended for a sleep or an invoked task. The process will be stopped. */
  | { kind: "suspended" }
  /** The run was cancelled. Stop without reporting anything. */
  | { kind: "cancelled" }
  /** The run fails, and a replay would fail the same way. */
  | { kind: "failed"; error: DeterminismError | FlowFailedError }
  /** The socket couldn't be reached. Report a system error if possible and exit, so the run recovers. */
  | { kind: "unreachable"; error: Error };

export function never<T>(): Promise<T> {
  return new Promise<T>(() => {});
}

/** The first halt wins, even if the workflow catches the error that caused it. */
export class Attempt {
  /** Settles when the attempt stops before the workflow function settles. */
  readonly halted: Promise<FlowHalt>;
  private reason?: FlowHalt;
  private resolveHalted!: (halt: FlowHalt) => void;

  constructor() {
    this.halted = new Promise((resolve) => {
      this.resolveHalted = resolve;
    });
  }

  /** Why the attempt stopped, once it has. */
  get halt(): FlowHalt | undefined {
    return this.reason;
  }

  setHalt(halt: FlowHalt): void {
    if (!this.reason) {
      this.reason = halt;
      this.resolveHalted(halt);
    }
  }

  /** A failure rejects with its error; any other halt never settles. */
  stop(halt: FlowHalt): Promise<never> {
    this.setHalt(halt);
    if (halt.kind === "failed") {
      return Promise.reject(halt.error);
    }
    return never();
  }

  /**
   * Pass step failures through to workflow code, and stop the attempt on
   * anything that ends it.
   */
  handleError(error: unknown): Promise<never> {
    if (error instanceof StepError) {
      throw error;
    }
    if (error instanceof DeterminismError || error instanceof FlowFailedError) {
      return this.stop({ kind: "failed", error });
    }
    if (error instanceof SocketHttpError && error.status >= 400 && error.status < 500) {
      // A 409 with no code comes from /run-subtask when the parent run is
      // canceled. Any other code, such as missing_start or attempt_conflict,
      // fails the run.
      if (error.status === 409 && (error.code === undefined || error.code === "run_cancelled")) {
        return this.stop({ kind: "cancelled" });
      }
      if (error.status !== 429) {
        const message = `Workflow step was rejected: ${error.message}`;
        if (error.status === 422 && error.code) {
          const { limit, value } = JSON.parse(error.body);
          const reason = error.code as TaskErrorBody["reason"];
          return this.stop({
            kind: "failed",
            error: new WorkflowLimitError(message, reason, limit, value),
          });
        }
        return this.stop({ kind: "failed", error: new FlowFailedError(message) });
      }
    }
    if (error instanceof RenderError) {
      throw error;
    }
    return this.stop({
      kind: "unreachable",
      error: error instanceof Error ? error : new Error(String(error)),
    });
  }
}
