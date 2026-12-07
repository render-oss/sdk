import { SocketHttpError } from "../uds.js";
import { Attempt } from "./attempt.js";
import { FlowScheduler, type RunOutcome } from "./scheduler.js";
import type { Resolved, WaitForAny, WaitResult, WaitTarget } from "./wait.js";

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
}

function newScheduler(options: Options = {}) {
  const starts: number[] = [];
  const waits: WaitTarget[][] = [];
  const waitForAny: WaitForAny = async (targets) => {
    waits.push(targets);
    return (options.wait ?? finishAll)(targets);
  };
  const scheduler = new FlowScheduler(new Attempt(), waitForAny);

  /** Add a step whose start resolves to its target, recording the start. */
  const step = (seq: number) =>
    scheduler.addWaitableStep(seq, {
      start: async () => {
        starts.push(seq);
        return options.start ? options.start(seq) : { target: target(seq) };
      },
    });
  return { scheduler, starts, waits, step };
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
      name: "settles a step that already finished without starting it",
      flow: (f) => f.scheduler.addWaitableStep(0, { finished: { value: "recorded" } }),
      outcome: { kind: "returned", value: "recorded" },
      starts: [],
      waits: [],
    },
    {
      name: "waits on a step that already started without starting it again",
      flow: (f) => f.scheduler.addWaitableStep(0, { target: target(0) }),
      outcome: { kind: "returned", value: "result 0" },
      starts: [],
      waits: [[target(0)]],
    },
    {
      name: "settles a step whose start finished it, without waiting",
      options: { start: async () => ({ finished: { value: undefined } }) },
      flow: (f) => f.step(0).then(() => "awake"),
      outcome: { kind: "returned", value: "awake" },
      starts: [0],
      waits: [],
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

  it("fails the run when the workflow awaits something other than a step", async () => {
    const { scheduler } = newScheduler();

    const result = await scheduler.run(() => new Promise((resolve) => setTimeout(resolve, 20)));

    expect(result).toMatchObject({ kind: "halted", halt: { kind: "failed" } });
    expect(
      result.kind === "halted" && result.halt.kind === "failed" && result.halt.error.message,
    ).toMatch(NOT_A_CTX_CALL_RE);
  });
});
