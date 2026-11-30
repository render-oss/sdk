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
} from "../errors.js";

export const getApiError = (
  message: string,
  response: Response,
  context: string,
  code?: string,
): Error => {
  const statusCode = response.status;
  const errorMessage = `${context}: ${message}`;

  if (statusCode >= 500) {
    return new ServerError(errorMessage, statusCode, message);
  }
  const ErrorClass = clientErrorForCode(code);
  return new ErrorClass(errorMessage, statusCode, message, code);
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
