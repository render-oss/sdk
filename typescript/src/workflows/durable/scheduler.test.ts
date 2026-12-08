import { SocketHttpError } from "../uds.js";
import { Attempt } from "./attempt.js";
import type { RecordedBatches } from "./batches.js";
import { FlowScheduler, type RunOutcome } from "./scheduler.js";
import type { Resolved, WaitForBatch, WaitResult, WaitTarget } from "./wait.js";

const NOT_A_CTX_CALL_RE = /waiting on something other than a ctx call/;

const target = (seq: number): WaitTarget => ({ seq });

function finishAll(targets: WaitTarget[]): WaitResult {
  return {
    action: "done",
    finished: targets.map((target) => ({
      seq: target.seq,
      finished: { value: `result ${target.seq}` },
    })),
  };
}

/** Holds back every start's answer until the start for seq `release` has begun. */
function answerAfter(release: number): (seq: number) => Promise<Resolved> {
  let begun!: () => void;
  const released = new Promise<void>((resolve) => {
    begun = resolve;
  });
  return async (seq) => {
    if (seq === release) {
      begun();
    }
    await released;
    return { target: target(seq) };
  };
}

interface Options {
  start?: (seq: number) => Promise<Resolved>;
  wait?: (targets: WaitTarget[]) => WaitResult;
  recorded?: RecordedBatches;
}

function newScheduler(options: Options = {}) {
  const starts: number[] = [];
  const waits: WaitTarget[][] = [];
  const waitBatches: number[] = [];
  /** [seq, batch] for each inline step recorded. */
  const inlineBatches: [number, number][] = [];
  const waitOnSocket: WaitForBatch = async (targets, batch) => {
    waits.push(targets);
    waitBatches.push(batch);
    return (options.wait ?? finishAll)(targets);
  };
  const scheduler = new FlowScheduler(new Attempt(), waitOnSocket, options.recorded);

  /** Add a step whose start resolves to its target, recording the start. */
  const step = (seq: number) =>
    scheduler.addWaitableStep(seq, {
      start: async () => {
        starts.push(seq);
        return options.start ? options.start(seq) : { target: target(seq) };
      },
    });
  /** Add an inline step that runs until gate settles. */
  const inline = (seq: number, gate?: Promise<void>) =>
    scheduler.addWaitableStep(seq, {
      start: async () => ({
        running: (async () => {
          await gate;
          return async (batch: number) => {
            inlineBatches.push([seq, batch]);
            return { value: `inline ${seq}` };
          };
        })(),
      }),
    });
  return { scheduler, starts, waits, waitBatches, inlineBatches, step, inline };
}

type Fakes = ReturnType<typeof newScheduler>;

describe("FlowScheduler", () => {
  it.each<{
    name: string;
    options?: Options;
    flow: (fakes: Fakes) => Promise<unknown>;
    outcome: Partial<RunOutcome> & { value?: unknown };
    starts: number[];
    waits: WaitTarget[][];
  }>([
    {
      name: "starts each step, then waits on everything awaited at once",
      flow: (f) => Promise.all([f.step(0), f.step(1), f.step(2)]),
      outcome: { kind: "returned", value: ["result 0", "result 1", "result 2"] },
      starts: [0, 1, 2],
      waits: [[target(0), target(1), target(2)]],
    },
    {
      name: "sends starts without waiting for earlier ones to be answered",
      options: { start: answerAfter(1) },
      flow: (f) => Promise.all([f.step(0), f.step(1)]),
      outcome: { kind: "returned", value: ["result 0", "result 1"] },
      starts: [0, 1],
      waits: [[target(0), target(1)]],
    },
    {
      name: "starts a step nothing awaits before the run returns",
      flow: async (f) => {
        f.step(0);
        return "done";
      },
      outcome: { kind: "returned", value: "done" },
      starts: [0],
      waits: [],
    },
    {
      name: "doesn't wait on a step nothing awaits",
      flow: (f) => {
        f.step(0);
        return f.step(1);
      },
      outcome: { kind: "returned", value: "result 1" },
      starts: [0, 1],
      waits: [[target(1)]],
    },
    {
      name: "waits again on what's still running",
      options: { wait: (targets) => finishAll(targets.slice(0, 1)) },
      flow: (f) => Promise.all([f.step(0), f.step(1)]),
      outcome: { kind: "returned", value: ["result 0", "result 1"] },
      starts: [0, 1],
      waits: [[target(0), target(1)], [target(1)]],
    },
    {
      name: "settles whichever step finishes first in a race",
      options: { wait: (targets) => finishAll(targets.filter((t) => t.seq === 1)) },
      flow: (f) => Promise.race([f.step(0), f.step(1)]),
      outcome: { kind: "returned", value: "result 1" },
      starts: [0, 1],
      waits: [[target(0), target(1)]],
    },
    {
      name: "waits on a step that already started without starting it again",
      flow: (f) => f.scheduler.addWaitableStep(0, { target: target(0) }),
      outcome: { kind: "returned", value: "result 0" },
      starts: [],
      waits: [[target(0)]],
    },
    {
      name: "rejects the workflow's promise with a step's error",
      options: {
        wait: () => ({
          action: "done",
          finished: [{ seq: 0, finished: { error: new Error("declined") } }],
        }),
      },
      flow: (f) => f.step(0).catch((error: Error) => error.message),
      outcome: { kind: "returned", value: "declined" },
      starts: [0],
      waits: [[target(0)]],
    },
    {
      name: "suspends when the wait says to",
      options: { wait: () => ({ action: "suspending" }) },
      flow: (f) => f.step(0),
      outcome: { kind: "halted", halt: { kind: "suspended" } },
      starts: [0],
      waits: [[target(0)]],
    },
    {
      name: "stops as cancelled when a start is rejected with a 409",
      options: {
        start: async () => {
          throw new SocketHttpError(409, '{"message":"parent run is canceled"}');
        },
      },
      flow: (f) => f.step(0),
      outcome: { kind: "halted", halt: { kind: "cancelled" } },
      starts: [0],
      waits: [],
    },
  ])("$name", async ({ options, flow, outcome, starts, waits }) => {
    const fakes = newScheduler(options);

    const result = await fakes.scheduler.run(() => flow(fakes));

    expect(result).toMatchObject(outcome);
    expect(fakes.starts).toEqual(starts);
    expect(fakes.waits).toEqual(waits);
  });

  it("settles the first inline step to finish, and records the rest before returning", async () => {
    const f = newScheduler();
    let releaseSlow!: () => void;
    const slowGate = new Promise<void>((resolve) => {
      releaseSlow = resolve;
    });

    // Finishes after the flow blocks, so the scheduler is waiting on both.
    const fastGate = new Promise<void>((resolve) => setImmediate(() => setImmediate(resolve)));

    const outcome = await f.scheduler.run(async () => {
      const winner = await Promise.race([f.inline(0, slowGate), f.inline(1, fastGate)]);
      releaseSlow();
      return winner;
    });

    expect(outcome).toEqual({ kind: "returned", value: "inline 1" });
    expect(f.inlineBatches).toEqual([
      [1, 1],
      [0, 2],
    ]);
    expect(f.waits).toEqual([]);
  });

  it("records inline steps that finish together as one batch, settling them in seq order", async () => {
    const f = newScheduler();
    const settled: number[] = [];
    const track = (seq: number, promise: Promise<unknown>) =>
      promise.then(() => {
        settled.push(seq);
      });
    // Step 0 finishes a few microtasks after step 1, before the flow blocks.
    const later = Promise.resolve()
      .then(() => {})
      .then(() => {});

    await f.scheduler.run(() => Promise.all([track(0, f.inline(0, later)), track(1, f.inline(1))]));

    expect(f.inlineBatches).toEqual([
      [1, 1],
      [0, 1],
    ]);
    expect(settled).toEqual([0, 1]);
  });

  it("settles each recorded batch in order, then waits on the socket with the next batch", async () => {
    const settledInOrder: number[] = [];
    const f = newScheduler({
      wait: () => ({ action: "suspending" }),
      recorded: {
        batches: [
          [{ seq: 1, finished: { value: "recorded 1" } }],
          [
            { seq: 0, finished: { value: "recorded 0" } },
            { seq: 2, finished: { value: "recorded 2" } },
          ],
        ],
        next: 3,
      },
    });
    const replayed = (seq: number) =>
      f.scheduler.addWaitableStep(seq, { replayed: true }).then(() => {
        settledInOrder.push(seq);
      });

    const outcome = await f.scheduler.run(async () => {
      await Promise.all([replayed(0), replayed(1), replayed(2)]);
      return f.step(3);
    });

    expect(outcome).toEqual({ kind: "halted", halt: { kind: "suspended" } });
    expect(settledInOrder).toEqual([1, 0, 2]);
    expect(f.waits).toEqual([[target(3)]]);
    expect(f.waitBatches).toEqual([3]);
  });

  it("numbers inline and socket batches from one count", async () => {
    const f = newScheduler();

    await f.scheduler.run(async () => {
      await f.step(0);
      await f.inline(1);
      return f.step(2);
    });

    expect(f.waitBatches).toEqual([1, 3]);
    expect(f.inlineBatches).toEqual([[1, 2]]);
  });

  it("fails the run when the workflow awaits something other than a step", async () => {
    const { scheduler } = newScheduler();

    const result = await scheduler.run(() => new Promise((resolve) => setTimeout(resolve, 20)));

    expect(result).toMatchObject({ kind: "halted", halt: { kind: "failed" } });
    expect(
      result.kind === "halted" && result.halt.kind === "failed" && result.halt.error.message,
    ).toMatch(NOT_A_CTX_CALL_RE);
  });
});
