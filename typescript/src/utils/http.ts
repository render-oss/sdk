import type { ErrorEvent } from "eventsource";
import {
  ClientError,
  SandboxGroupDefaultNotDeletableError,
  SandboxGroupSuspendedError,
  SandboxImageInUseError,
  SandboxImageNotFoundError,
  SandboxImageNotReadyError,
  SandboxPortNotExposedError,
  SandboxSnapshotNotFoundError,
  SandboxSnapshotNotReadyError,
  SandboxSnapshotPlanMismatchError,
  ServerError,
  SharedFilesystemInUseError,
} from "../errors.js";

export const getApiError = (
  message: string,
  response: Response,
  context: string,
  code?: string,
): Error => {
  const statusCode = response.status;
  const errorMessage = `${context}: ${message}`;

  const error =
    statusCode >= 500
      ? new ServerError(errorMessage, statusCode, message)
      : new (clientErrorForCode(code))(errorMessage, statusCode, message, code);
  return Object.assign(error, errorContext(response.headers));
};

/**
 * The request ID, Retry-After and rate limit from an error response's headers.
 * Calls to a sandbox don't pass through the API, so they carry the edge
 * proxy's Rndr-ID instead of render-request-id.
 */
export const errorContext = (
  headers: Headers,
): Pick<ServerError, "requestId" | "retryAfter" | "rateLimit"> => {
  // The API sends the three RateLimit-* headers together, so one stands for all.
  const limit = headers.get("RateLimit-Limit");
  const retryAfter = headers.get("Retry-After");
  return {
    requestId: headers.get("render-request-id") ?? headers.get("Rndr-ID") ?? undefined,
    retryAfter: retryAfter === null ? undefined : retryAfterSeconds(retryAfter),
    rateLimit:
      limit === null
        ? undefined
        : {
            limit: Number(limit),
            remaining: Number(headers.get("RateLimit-Remaining")),
            reset: Number(headers.get("RateLimit-Reset")),
          },
  };
};

const DELAY_SECONDS = /^\d+$/;

/** Retry-After is either a number of seconds or an HTTP date to wait until. */
const retryAfterSeconds = (value: string): number | undefined => {
  if (DELAY_SECONDS.test(value)) return Number(value);
  const retryAt = Date.parse(value);
  if (Number.isNaN(retryAt)) return undefined;
  return Math.max(0, Math.floor((retryAt - Date.now()) / 1000));
};

const clientErrorForCode = (code?: string): typeof ClientError => {
  switch (code) {
    case "snapshot_creating":
    case "snapshot_not_available":
      return SandboxSnapshotNotReadyError;
    case "snapshot_plan_mismatch":
      return SandboxSnapshotPlanMismatchError;
    case "snapshot_not_found":
      return SandboxSnapshotNotFoundError;
    case "default_sandbox_group_not_deletable":
      return SandboxGroupDefaultNotDeletableError;
    case "sandbox_group_suspended":
      return SandboxGroupSuspendedError;
    // The API still calls images builds in its error codes.
    case "build_not_succeeded":
      return SandboxImageNotReadyError;
    case "build_not_found":
      return SandboxImageNotFoundError;
    case "image_in_use":
      return SandboxImageInUseError;
    case "port_not_exposed":
      return SandboxPortNotExposedError;
    case "shared_filesystem_in_use":
      return SharedFilesystemInUseError;
    default:
      return ClientError;
  }
};

/**
 * Helper function to determine if an EventSource (or HTTP) error is connection related.
 * We return standard HTTP status codes from our API and `eventsource` has
 * a non-standard `code` property on it's `ErrorEvent` we can use to check the
 * returned HTTP status code.
 */
export const isConnectionError = (error?: ErrorEvent | number): boolean => {
  if (error) {
    const status = typeof error === "number" ? error : error.code;
    if (status !== undefined) {
      // 408 (Timeout) and 429 (Too Many Requests) are retriable/transient,
      // other 4xx errors are client errors and not connection related.
      if (status >= 400 && status < 500 && status !== 408 && status !== 429) {
        return false;
      }
    }
  }
  return true;
};
