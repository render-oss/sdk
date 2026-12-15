import { randomUUID } from "node:crypto";
import http from "node:http";
import { inputQuery } from "../startup.js";
import { getUserAgent } from "../version.js";
import { encodeArgs, encodeOutput } from "./encoding.js";

import type {
  CallbackRequest,
  FlowMetadata,
  GetInputResponse,
  GetSubtaskResultRequest,
  GetSubtaskResultResponse,
  RegisterTasksRequest,
  RunSubtaskRequest,
  RunSubtaskResponse,
  SignalRequest,
  SleepRequest,
  StepAttemptRequest,
  StepAttemptResponse,
  StepCompleteRequest,
  StepCompleteResponse,
  StepKey,
  StepStartRequest,
  StepStartResponse,
  TaskErrorBody,
  TaskMetadata,
  WaitTargetsRequest,
  WaitTargetsResponse,
} from "./types.js";

// Total retry window is ~5 minutes (303.75 seconds)
const UDS_MAX_RETRIES = 25;
const UDS_INITIAL_DELAY_MS = 250;
const UDS_BACKOFF_FACTOR = 2;
const UDS_MAX_DELAY_MS = 16_000;
const CLIENT_ERROR_RE = /^HTTP 4\d{2}:/;
const RETRY_ERROR_RE = /^HTTP 429:/;
// Every request has a timeout, so a hung socket fails and retries instead of
// blocking the attempt forever. A timeout counts against UDS_MAX_RETRIES like
// any other transient error.
//
// The default covers every call renderd answers without holding. The slowest
// of those, /input and /get-subtask-result, can spend ~40s in renderd's
// object-storage not-found backoff before the download itself.
const UDS_DEFAULT_TIMEOUT_MS = 60_000;

/**
 * An HTTP error status from the socket server. The message keeps the
 * `HTTP <status>: <body>` form.
 */
export class SocketHttpError extends Error {
  constructor(
    readonly status: number,
    readonly body: string,
  ) {
    super(`HTTP ${status}: ${body}`);
    this.name = "SocketHttpError";
  }

  /** The `code` field of a JSON error body, if there is one. */
  get code(): string | undefined {
    try {
      const code = JSON.parse(this.body)?.code;
      return typeof code === "string" ? code : undefined;
    } catch {
      return undefined;
    }
  }
}

/**
 * Unix Domain Socket client for communicating with the workflow system
 */
export class UDSClient {
  constructor(private readonly socketPath: string) {}

  /**
   * Get task input and name
   */
  async getInput(): Promise<GetInputResponse> {
    return this.request<GetInputResponse>(`/input${inputQuery()}`, "GET");
  }

  private buildCallbackBody(results?: any, error?: string | TaskErrorBody): CallbackRequest {
    // A result wins over an error; with neither, the task completed with no
    // output, which encodes as "".
    if (results !== undefined || !error) {
      return {
        complete: {
          output: encodeOutput(results),
        },
      };
    }

    return {
      error: typeof error === "string" ? { details: error } : error,
    };
  }

  /**
   * Send task result or error
   */
  async sendCallback(results?: any, error?: string | TaskErrorBody): Promise<void> {
    await this.request<void>("/callback", "POST", this.buildCallbackBody(results, error));
  }

  /**
   * Run a subtask from a plain task.
   */
  async runSubtask(taskName: string, input: any[]): Promise<string> {
    // Build the body outside request(), which retries internally, so every
    // retry resends the same idempotency_key and created_at.
    return this.startSubtask({
      task_name: taskName,
      input: encodeArgs(input),
      idempotency_key: randomUUID(),
      created_at: new Date().toISOString(),
    });
  }

  /**
   * Run a subtask as a flow's step.
   */
  async runFlowSubtask(taskName: string, input: any[], step: StepKey): Promise<string> {
    return this.startSubtask({
      task_name: taskName,
      input: encodeArgs(input),
      created_at: new Date().toISOString(),
      step_key: step,
    });
  }

  private async startSubtask(body: RunSubtaskRequest): Promise<string> {
    const response = await this.request<RunSubtaskResponse>("/run-subtask", "POST", body);
    return response.task_run_id;
  }

  /**
   * Get subtask result
   */
  async getSubtaskResult(subtaskId: string): Promise<GetSubtaskResultResponse> {
    const body: GetSubtaskResultRequest = {
      task_run_id: subtaskId,
    };
    return this.request<GetSubtaskResultResponse>("/get-subtask-result", "POST", body);
  }

  /**
   * Record an inline step's start, before its first attempt runs
   */
  async stepStart(body: StepStartRequest): Promise<StepStartResponse> {
    return this.request<StepStartResponse>("/step-inline/start", "POST", body);
  }

  /**
   * Record a failed attempt of an inline step that will be retried
   */
  async stepAttempt(body: StepAttemptRequest): Promise<StepAttemptResponse> {
    return this.request<StepAttemptResponse>("/step-inline/attempt", "POST", body);
  }

  /**
   * Record an inline step's outcome
   */
  async stepComplete(body: StepCompleteRequest): Promise<StepCompleteResponse> {
    return this.request<StepCompleteResponse>("/step-inline/complete", "POST", body);
  }

  /**
   * Record a sleep step. The server schedules its wake and answers right away.
   */
  async stepSleep(body: SleepRequest): Promise<void> {
    await this.request<void>("/step-sleep", "POST", body);
  }

  /**
   * Record a signal step. The server answers right away; the signal itself
   * arrives through /wait. See SignalRequest for the contract.
   */
  async stepSignal(body: SignalRequest): Promise<void> {
    await this.request<void>("/step-signal", "POST", body);
  }

  async wait(body: WaitTargetsRequest): Promise<WaitTargetsResponse> {
    return this.request<WaitTargetsResponse>("/wait", "POST", body);
  }

  /**
   * Register tasks with the workflow system
   */
  async registerTasks(tasks: TaskMetadata[], workflows: FlowMetadata[] = []): Promise<void> {
    const body: RegisterTasksRequest = {
      tasks: [
        ...tasks.map((task) => ({
          name: task.name,
          options: task.options,
        })),
        ...workflows.map((workflow) => ({
          name: workflow.name,
          options: workflow.options,
          workflow: true,
        })),
      ],
    };
    await this.request<void>("/register-tasks", "POST", body);
  }

  /**
   * Make a request to the Unix socket with retry on transient errors,
   * including timeouts.
   */
  private async request<T>(
    path: string,
    method: string,
    body?: any,
    timeoutMs: number = UDS_DEFAULT_TIMEOUT_MS,
  ): Promise<T> {
    const bodyString = body ? JSON.stringify(body) : "";
    let lastError: Error = new Error("UDS request failed");

    for (let attempt = 0; attempt < UDS_MAX_RETRIES; attempt++) {
      try {
        return await this.requestOnce<T>(path, method, bodyString, timeoutMs);
      } catch (e) {
        lastError = e instanceof Error ? e : new Error(String(e));

        // Don't retry on 4xx client errors except for 429s (rate limited)
        if (CLIENT_ERROR_RE.test(lastError.message) && !RETRY_ERROR_RE.test(lastError.message)) {
          throw lastError;
        }

        if (attempt < UDS_MAX_RETRIES - 1) {
          const delay = Math.min(
            UDS_INITIAL_DELAY_MS * UDS_BACKOFF_FACTOR ** attempt,
            UDS_MAX_DELAY_MS,
          );
          console.warn(
            `Request to Render failed (attempt ${attempt + 1}/${UDS_MAX_RETRIES}), ` +
              `retrying in ${delay}ms: ${lastError.message}`,
          );
          await new Promise<void>((resolve) => setTimeout(resolve, delay));
        }
      }
    }

    throw lastError;
  }

  /**
   * Make a single request to the Unix socket (no retry). A socket idle for
   * `timeoutMs` fails the request.
   */
  private async requestOnce<T>(
    path: string,
    method: string,
    bodyString: string,
    timeoutMs: number,
  ): Promise<T> {
    return new Promise((resolve, reject) => {
      const req = http.request(
        {
          socketPath: this.socketPath,
          path: path,
          method: method,
          headers: {
            "Content-Length": Buffer.byteLength(bodyString),
            "Content-Type": "application/json",
            "User-Agent": getUserAgent(),
          },
        },
        async (res) => {
          const chunks: Buffer[] = [];
          for await (const chunk of res) chunks.push(chunk);
          const responseBody = Buffer.concat(chunks).toString();

          if (res.statusCode && res.statusCode >= 400) {
            reject(new SocketHttpError(res.statusCode, responseBody));
            return;
          }

          if (responseBody.length === 0) {
            resolve(undefined as T);
            return;
          }

          try {
            resolve(JSON.parse(responseBody));
          } catch (error) {
            reject(error);
          }
        },
      );
      req.on("error", (error) => {
        reject(error);
      });
      req.setTimeout(timeoutMs, () => {
        req.destroy(new Error(`Request to ${path} timed out after ${timeoutMs}ms`));
      });

      // Write the body to the request
      req.end(bodyString);
    });
  }
}
