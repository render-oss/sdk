import type { StepRecord } from "../types.js";
import { waitInBatches } from "./batches.js";
import type { WaitForBatch, WaitTarget } from "./wait.js";

const b64 = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64");

const step = (seq: number, batch?: number): StepRecord => ({
  step_key: { seq },
  type: "invoked",
  task_name: "work",
  workflow_attempt: 0,
  output: b64([`result ${seq}`]),
  started_at: "2026-11-24T00:00:00Z",
  completed_at: "2026-11-24T00:00:01Z",
  ...(batch && { completion_batch: batch }),
});

describe("waitInBatches", () => {
  it("serves each recorded batch in order, then waits on the socket with the next batch", async () => {
    const socketWaits: [WaitTarget[], number][] = [];
    const socket: WaitForBatch = async (targets, batch) => {
      socketWaits.push([targets, batch]);
      return { action: "suspending" };
    };
    const waitForAny = waitInBatches([step(2, 2), step(1, 1), step(0, 2), step(3)], socket);
    const targets = [{ seq: 0 }, { seq: 1 }, { seq: 2 }];

    expect(await waitForAny(targets)).toEqual({
      action: "done",
      finished: [{ seq: 1, finished: { value: "result 1" } }],
    });
    expect(await waitForAny(targets)).toEqual({
      action: "done",
      finished: [
        { seq: 0, finished: { value: "result 0" } },
        { seq: 2, finished: { value: "result 2" } },
      ],
    });
    expect(await waitForAny([{ seq: 4 }])).toEqual({ action: "suspending" });
    expect(socketWaits).toEqual([[[{ seq: 4 }], 3]]);
  });

  it("sends the next batch number, advancing only after a wait settles steps", async () => {
    const sent: number[] = [];
    const answers = ["suspending", "done", "done"] as const;
    const waitForAny = waitInBatches([], async (_targets, batch) => {
      sent.push(batch);
      return answers[sent.length - 1] === "done"
        ? { action: "done", finished: [{ seq: sent.length, finished: { value: batch } }] }
        : { action: "suspending" };
    });

    for (let i = 0; i < 3; i++) {
      await waitForAny([{ seq: 1 }]);
    }

    expect(sent).toEqual([1, 1, 2]);
  });
});
