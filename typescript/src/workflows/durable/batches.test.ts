import type { StepRecord } from "../types.js";
import { recordedBatches } from "./batches.js";

const b64 = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64");

const step = (seq: number, batch?: number, type = "invoked"): StepRecord => ({
  step_key: { seq },
  type,
  task_name: "work",
  workflow_attempt: 0,
  output: b64([`result ${seq}`]),
  started_at: "2026-11-24T00:00:00Z",
  completed_at: "2026-11-24T00:00:01Z",
  ...(batch && { completion_batch: batch }),
});

describe("recordedBatches", () => {
  it.each<{ name: string; history: StepRecord[]; batches: number[][]; next: number }>([
    { name: "no history", history: [], batches: [], next: 1 },
    {
      name: "groups steps by batch, in batch then seq order",
      history: [step(2, 2), step(1, 1), step(0, 2)],
      batches: [[1], [0, 2]],
      next: 3,
    },
    {
      name: "skips steps without a batch",
      history: [step(0, 1), step(1)],
      batches: [[0]],
      next: 2,
    },
    {
      name: "skips open steps",
      history: [step(0, 1), { ...step(1), completed_at: undefined }],
      batches: [[0]],
      next: 2,
    },
  ])("$name", ({ history, batches, next }) => {
    const recorded = recordedBatches(history);

    expect(recorded.batches.map((batch) => batch.map((s) => s.seq))).toEqual(batches);
    expect(recorded.next).toBe(next);
  });

  it("names an inline step's error after the step", () => {
    const failed: StepRecord = {
      ...step(0, 1, "inline"),
      task_name: "charge",
      output: undefined,
      error: { name: "Error", message: "declined" },
    };

    const [[finished]] = recordedBatches([failed]).batches;

    expect(finished.finished).toMatchObject({
      error: { message: expect.stringContaining("charge") },
    });
  });
});
