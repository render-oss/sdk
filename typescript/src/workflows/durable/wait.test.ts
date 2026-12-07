import type { WaitTargetsResponse } from "../types.js";
import { StepError } from "./errors.js";
import { waitResultFrom } from "./wait.js";

const b64 = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64");

describe("waitResultFrom", () => {
  it.each<{ name: string; response: WaitTargetsResponse; expected: unknown }>([
    {
      name: "suspends when the server suspends",
      response: { action: "suspending", results: [{ step_key: { seq: 0 }, resolved: false }] },
      expected: { action: "suspending" },
    },
    {
      name: "settles a resolved step with its decoded output",
      response: {
        action: "proceed",
        results: [{ step_key: { seq: 0 }, resolved: true, result: { output: b64(["paid"]) } }],
      },
      expected: { action: "done", finished: [{ seq: 0, finished: { value: "paid" } }] },
    },
    {
      name: "settles a resolved step without a result, such as a sleep, with nothing",
      response: { action: "proceed", results: [{ step_key: { seq: 2 }, resolved: true }] },
      expected: { action: "done", finished: [{ seq: 2, finished: { value: undefined } }] },
    },
    {
      name: "leaves out steps that are still open",
      response: {
        action: "proceed",
        results: [
          { step_key: { seq: 0 }, resolved: false },
          { step_key: { seq: 1 }, resolved: true, result: { output: b64([1]) } },
        ],
      },
      expected: { action: "done", finished: [{ seq: 1, finished: { value: 1 } }] },
    },
  ])("$name", ({ response, expected }) => {
    expect(waitResultFrom(response)).toEqual(expected);
  });

  it("settles a failed step with a StepError", () => {
    const result = waitResultFrom({
      action: "proceed",
      results: [
        {
          step_key: { seq: 0 },
          resolved: true,
          result: { error: { name: "TaskError", message: "card declined" } },
        },
      ],
    });

    expect(result.action).toBe("done");
    const [step] = result.action === "done" ? result.finished : [];
    const error = step && "error" in step.finished ? step.finished.error : undefined;
    expect(error).toBeInstanceOf(StepError);
    expect((error as StepError).message).toBe("card declined");
  });
});
