import type { StepKey } from "../types.js";
import type { UDSClient } from "../uds.js";
import type { Resolved } from "./wait.js";

/** Each method returns a start for the scheduler to call. */
export interface StepStarter {
  invoke(stepKey: StepKey, taskName: string, args: unknown[]): () => Promise<Resolved>;
  sleep(stepKey: StepKey, durationMs: number): () => Promise<Resolved>;
  signal(stepKey: StepKey, channelName: string): () => Promise<Resolved>;
}

export function stepStarterOnSocket(client: UDSClient): StepStarter {
  return {
    invoke: (stepKey, taskName, args) => async () => {
      await client.runFlowSubtask(taskName, args, stepKey);
      return { target: stepKey };
    },
    sleep: (stepKey, durationMs) => async () => {
      // The server keeps the first wake time it recorded, so an open sleep can start again.
      await client.stepSleep({ step_key: stepKey, duration_ms: durationMs });
      return { target: stepKey };
    },
    signal: (stepKey, channelName) => async () => {
      await client.stepSignal({ step_key: stepKey, signal_channel: channelName });
      return { target: stepKey };
    },
  };
}
