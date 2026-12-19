/**
 * Base error class for all Render SDK errors
 */
export class RenderError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "RenderError";
    Object.setPrototypeOf(this, RenderError.prototype);
  }
}

/**
 * Error for task execution failures
 */
export class TaskRunError extends RenderError {
  constructor(
    message: string,
    public taskRunId?: string,
    public taskError?: string,
  ) {
    super(message);
    this.name = "TaskRunError";
    Object.setPrototypeOf(this, TaskRunError.prototype);
  }
}

/**
 * A rate limit as the API reported it in the RateLimit-* headers
 */
export interface RateLimit {
  /** How many requests the window allows */
  limit: number;
  /** How many requests are left in the window */
  remaining: number;
  /** Seconds until the window resets */
  reset: number;
}

/**
 * Error for HTTP client errors (4xx)
 */
export class ClientError extends RenderError {
  /** Identifies the request for Render support, when the response carried one */
  requestId?: string;
  /** Seconds the API asked you to wait before retrying, from Retry-After */
  retryAfter?: number;
  /** Your rate limit as of this response, when the response reported one */
  rateLimit?: RateLimit;

  constructor(
    message: string,
    public statusCode: number,
    public response?: any,
    public code?: string,
  ) {
    super(message);
    this.name = "ClientError";
    Object.setPrototypeOf(this, ClientError.prototype);
  }
}

/**
 * The snapshot does not exist, is deleted or expired, or belongs to another sandbox group
 */
export class SandboxSnapshotNotFoundError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxSnapshotNotFoundError";
    Object.setPrototypeOf(this, SandboxSnapshotNotFoundError.prototype);
  }
}

/** The sandbox does not exist or has been terminated. */
export class SandboxNotFoundError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxNotFoundError";
    Object.setPrototypeOf(this, SandboxNotFoundError.prototype);
  }
}

/**
 * The sandbox has ended (`terminated` or `errored`), for example because it passed its timeout.
 * It can't run commands or transfer files, so retrying won't help.
 */
export class SandboxEndedError extends ClientError {
  constructor(
    message: string,
    statusCode: number,
    public sandboxStatus: "terminated" | "errored",
    response?: any,
    code?: string,
  ) {
    super(message, statusCode, response, code);
    this.name = "SandboxEndedError";
    Object.setPrototypeOf(this, SandboxEndedError.prototype);
  }
}

/**
 * The snapshot is not `available`: its capture is still in progress or has failed
 */
export class SandboxSnapshotNotReadyError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxSnapshotNotReadyError";
    Object.setPrototypeOf(this, SandboxSnapshotNotReadyError.prototype);
  }
}

/**
 * A `runtime` snapshot was restored onto a different `plan` than its source sandbox
 */
export class SandboxSnapshotPlanMismatchError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxSnapshotPlanMismatchError";
    Object.setPrototypeOf(this, SandboxSnapshotPlanMismatchError.prototype);
  }
}

/**
 * The delete named the workspace's default sandbox group. Make another group the default first
 * with `setDefaultGroup()`.
 */
export class SandboxGroupDefaultNotDeletableError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxGroupDefaultNotDeletableError";
    Object.setPrototypeOf(this, SandboxGroupDefaultNotDeletableError.prototype);
  }
}

/**
 * The sandbox group is suspended
 */
export class SandboxGroupSuspendedError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxGroupSuspendedError";
    Object.setPrototypeOf(this, SandboxGroupSuspendedError.prototype);
  }
}

/**
 * No image in the sandbox group has the requested ID or name
 */
export class SandboxImageNotFoundError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxImageNotFoundError";
    Object.setPrototypeOf(this, SandboxImageNotFoundError.prototype);
  }
}

/**
 * The image has not `succeeded`: it is still `pending` or `running`, or it `failed`
 */
export class SandboxImageNotReadyError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxImageNotReadyError";
    Object.setPrototypeOf(this, SandboxImageNotReadyError.prototype);
  }
}

/**
 * The delete named an image that sandboxes or snapshots still use. The message names them.
 */
export class SandboxImageInUseError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxImageInUseError";
    Object.setPrototypeOf(this, SandboxImageInUseError.prototype);
  }
}

/**
 * No shared filesystem exists with the given filesystem ID.
 */
export class SharedFilesystemNotFoundError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SharedFilesystemNotFoundError";
    Object.setPrototypeOf(this, SharedFilesystemNotFoundError.prototype);
  }
}

/**
 * Delete failed because the shared filesystem is currently in use.
 */
export class SharedFilesystemInUseError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SharedFilesystemInUseError";
    Object.setPrototypeOf(this, SharedFilesystemInUseError.prototype);
  }
}

/**
 * The credential, or the sandbox group it is addressed through, does not exist. `restore()` also
 * throws it for a version the credential does not retain.
 */
export class SandboxCredentialNotFoundError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxCredentialNotFoundError";
    Object.setPrototypeOf(this, SandboxCredentialNotFoundError.prototype);
  }
}

/** The port is not exposed on the sandbox. */
export class SandboxPortNotExposedError extends ClientError {
  constructor(message: string, statusCode: number, response?: any, code?: string) {
    super(message, statusCode, response, code);
    this.name = "SandboxPortNotExposedError";
    Object.setPrototypeOf(this, SandboxPortNotExposedError.prototype);
  }
}

/**
 * The sandbox already exposes as many ports as it can. Hide a port before you expose another.
 */
export class SandboxPortLimitExceededError extends ClientError {
  constructor(
    message: string,
    statusCode: number,
    /** The maximum number of ports a sandbox can expose. */
    public limit: number | undefined,
    /** The number of ports the sandbox exposes. */
    public usage: number | undefined,
    response?: any,
    code?: string,
  ) {
    super(message, statusCode, response, code);
    this.name = "SandboxPortLimitExceededError";
    Object.setPrototypeOf(this, SandboxPortLimitExceededError.prototype);
  }
}

/** @deprecated Use `SandboxImageNotFoundError`. */
export const SandboxBuildNotFoundError = SandboxImageNotFoundError;
/** @deprecated Use `SandboxImageNotFoundError`. */
export type SandboxBuildNotFoundError = SandboxImageNotFoundError;

/** @deprecated Use `SandboxImageNotReadyError`. */
export const SandboxBuildNotReadyError = SandboxImageNotReadyError;
/** @deprecated Use `SandboxImageNotReadyError`. */
export type SandboxBuildNotReadyError = SandboxImageNotReadyError;

/**
 * While waiting for the sandbox to be `running`, it reached a status it can't run from:
 * `errored`, `terminated`, `suspending`, or `suspended`. The sandbox is left as it is.
 */
export class SandboxNotRunningError extends RenderError {
  constructor(
    message: string,
    public sandboxId: string,
    public sandboxStatus: string,
  ) {
    super(message);
    this.name = "SandboxNotRunningError";
    Object.setPrototypeOf(this, SandboxNotRunningError.prototype);
  }
}

/**
 * While waiting for the snapshot to be `available`, its capture failed
 */
export class SandboxSnapshotFailedError extends RenderError {
  constructor(
    message: string,
    public snapshotId: string,
    public snapshotError?: string,
  ) {
    super(message);
    this.name = "SandboxSnapshotFailedError";
    Object.setPrototypeOf(this, SandboxSnapshotFailedError.prototype);
  }
}

/**
 * Error for HTTP server errors (5xx)
 */
/**
 * While waiting for the image to be ready, its import failed. `failureReason` is the reason the
 * API reports, if any.
 */
export class SandboxImageFailedError extends RenderError {
  constructor(
    message: string,
    public imageId: string,
    public failureReason?: string,
  ) {
    super(message);
    this.name = "SandboxImageFailedError";
    Object.setPrototypeOf(this, SandboxImageFailedError.prototype);
  }
}

/**
 * The sandbox file is larger than the `maxSizeBytes` that `download()` accepts. The download stops
 * before it reads more than `maxSizeBytes`. Pass a larger `maxSizeBytes` to accept the file.
 */
export class SandboxDownloadTooLargeError extends RenderError {
  constructor(
    message: string,
    public sandboxId: string,
    public path: string,
    public maxSizeBytes: number,
  ) {
    super(message);
    this.name = "SandboxDownloadTooLargeError";
    Object.setPrototypeOf(this, SandboxDownloadTooLargeError.prototype);
  }
}

/**
 * `copyFrom()` could not write the sandbox file to `localPath`. `cause` is the file-system error,
 * such as one with code `ENOENT` or `EACCES`. An existing file at `localPath` is left as it was.
 */
export class SandboxDownloadError extends RenderError {
  constructor(
    message: string,
    public sandboxId: string,
    public path: string,
    public localPath: string,
    public cause: unknown,
  ) {
    super(message);
    this.name = "SandboxDownloadError";
    Object.setPrototypeOf(this, SandboxDownloadError.prototype);
  }
}

export class ServerError extends RenderError {
  /** Identifies the request for Render support, when the response carried one */
  requestId?: string;
  /** Seconds the API asked you to wait before retrying, from Retry-After */
  retryAfter?: number;
  /** Your rate limit as of this response, when the response reported one */
  rateLimit?: RateLimit;

  constructor(
    message: string,
    public statusCode: number,
    public response?: any,
  ) {
    super(message);
    this.name = "ServerError";
    Object.setPrototypeOf(this, ServerError.prototype);
  }
}

/**
 * Error for request timeouts
 */
export class TimeoutError extends RenderError {
  constructor(message: string) {
    super(message);
    this.name = "TimeoutError";
    Object.setPrototypeOf(this, TimeoutError.prototype);
  }
}

/**
 * The sandbox was not `running` before the wait timed out. The sandbox is left as it is and may
 * still become `running`. `lastStatus` is unset if no status check finished in time.
 */
export class SandboxWaitTimeoutError extends TimeoutError {
  constructor(
    message: string,
    public sandboxId: string,
    public timeoutMs: number,
    public lastStatus?: string,
  ) {
    super(message);
    this.name = "SandboxWaitTimeoutError";
    Object.setPrototypeOf(this, SandboxWaitTimeoutError.prototype);
  }
}

/**
 * The image did not succeed before the wait timed out. The import keeps running and may still
 * succeed. `lastStatus` is unset if no status check finished in time.
 */
export class SandboxImageWaitTimeoutError extends TimeoutError {
  constructor(
    message: string,
    public imageId: string,
    public timeoutMs: number,
    public lastStatus?: string,
  ) {
    super(message);
    this.name = "SandboxImageWaitTimeoutError";
    Object.setPrototypeOf(this, SandboxImageWaitTimeoutError.prototype);
  }
}

/**
 * The snapshot was not `available` before the wait timed out. It may still become `available`.
 * `lastStatus` is unset if no status check finished in time.
 */
export class SandboxSnapshotWaitTimeoutError extends TimeoutError {
  constructor(
    message: string,
    public snapshotId: string,
    public timeoutMs: number,
    public lastStatus?: string,
  ) {
    super(message);
    this.name = "SandboxSnapshotWaitTimeoutError";
    Object.setPrototypeOf(this, SandboxSnapshotWaitTimeoutError.prototype);
  }
}

/**
 * `create({ wait })` created the sandbox, but the wait for it to be `running` failed. The sandbox
 * still exists and is billed until it ends, so call `terminate(sandboxId)` if you don't want it.
 * `cause` is the error the wait threw, such as `SandboxNotRunningError`,
 * `SandboxWaitTimeoutError`, `AbortError`, or a request error.
 */
export class SandboxCreateWaitError extends RenderError {
  constructor(
    message: string,
    public sandboxId: string,
    public cause: unknown,
  ) {
    super(message);
    this.name = "SandboxCreateWaitError";
    Object.setPrototypeOf(this, SandboxCreateWaitError.prototype);
  }
}

/**
 * `snapshots.create({ wait })` created the snapshot, but the wait for it to be `available`
 * failed. The snapshot still exists, so delete it with `sandboxGroupId` and `snapshotId` if you
 * don't want it. Deleting fails with `SandboxSnapshotNotReadyError` while the capture is still
 * running. `cause` is the error the wait threw, such as `SandboxSnapshotFailedError`,
 * `SandboxSnapshotWaitTimeoutError`, `AbortError`, or a request error.
 */
export class SandboxSnapshotCreateWaitError extends RenderError {
  constructor(
    message: string,
    public snapshotId: string,
    public sandboxGroupId: string,
    public cause: unknown,
  ) {
    super(message);
    this.name = "SandboxSnapshotCreateWaitError";
    Object.setPrototypeOf(this, SandboxSnapshotCreateWaitError.prototype);
  }
}

/** A sandbox reported a terminal error while running a command. */
export class SandboxExecStreamError extends RenderError {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "SandboxExecStreamError";
    Object.setPrototypeOf(this, SandboxExecStreamError.prototype);
  }
}

/**
 * The sandbox can't run `spawn()` because it started before exec sessions were available.
 * Running sandboxes keep the server they booted with; create a new sandbox to use `spawn()`.
 */
export class SandboxSessionUnsupportedError extends RenderError {
  constructor(public sandboxId: string) {
    super(
      `Sandbox ${sandboxId} started before spawn() was available and can't run it. Create a new sandbox to use spawn().`,
    );
    this.name = "SandboxSessionUnsupportedError";
    Object.setPrototypeOf(this, SandboxSessionUnsupportedError.prototype);
  }
}

export class AbortError extends Error {
  constructor() {
    super("The operation was aborted.");
    this.name = "AbortError";
  }
}
