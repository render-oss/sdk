import type { StepRecord } from "../types.js";
import { type FinishedStep, settlementOf, type WaitForAny, type WaitForBatch } from "./wait.js";

/**
 * Settles completed steps one /wait batch per blocked wait, so a replay settles
 * them at the same points the live run did. It serves the batches history
 * recorded, in batch order, before it waits on the socket.
 *
 * Each live wait sends the next batch number, one more than the highest the run
 * has used. A retried wait sends the same number, since it settled nothing.
 */
export function waitInBatches(history: Iterable<StepRecord>, next: WaitForBatch): WaitForAny {
  const recorded = new Map<number, FinishedStep[]>();
  for (const step of history) {
    const batch = step.completion_batch;
    if (step.completed_at && batch !== undefined) {
      const finished = { seq: step.step_key.seq, finished: settlementOf(step) };
      recorded.set(batch, [...(recorded.get(batch) ?? []), finished]);
    }
  }
  const batches = [...recorded.keys()].sort((a, b) => a - b);
  const pending = batches.map((batch) => recorded.get(batch) ?? []);
  let nextBatch = (batches.at(-1) ?? 0) + 1;

  return async (targets) => {
    const batch = pending.shift();
    if (batch) {
      return { action: "done", finished: batch.sort((a, b) => a.seq - b.seq) };
    }
    const result = await next(targets, nextBatch);
    if (result.action === "done") {
      nextBatch++;
    }
    return result;
  };
}
