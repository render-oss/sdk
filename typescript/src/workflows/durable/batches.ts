import type { StepRecord } from "../types.js";
import { type FinishedStep, settlementOf } from "./wait.js";

export interface RecordedBatches {
  /** In batch order, each in seq order. */
  batches: FinishedStep[][];
  /** One more than the highest batch recorded. */
  next: number;
}

export function recordedBatches(history: Iterable<StepRecord>): RecordedBatches {
  const recorded = new Map<number, FinishedStep[]>();
  for (const step of history) {
    const batch = step.completion_batch;
    if (step.completed_at && batch !== undefined) {
      const name = step.type === "inline" ? step.task_name : undefined;
      const finished = { seq: step.step_key.seq, finished: settlementOf(step, name) };
      recorded.set(batch, [...(recorded.get(batch) ?? []), finished]);
    }
  }
  const numbers = [...recorded.keys()].sort((a, b) => a - b);
  return {
    batches: numbers.map((batch) => (recorded.get(batch) ?? []).sort((a, b) => a.seq - b.seq)),
    next: (numbers.at(-1) ?? 0) + 1,
  };
}
