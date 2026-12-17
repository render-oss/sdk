"""Sandbox-specific exceptions."""

from render.client.errors import ClientError, RenderError
from render.client.errors import TimeoutError as RenderTimeoutError


class SandboxNotFoundError(ClientError):
    """Raised when a sandbox does not exist or is no longer retrievable."""


class SandboxEndedError(ClientError):
    """Raised when a sandbox has ended (terminated or errored), for example
    because it passed its timeout. It can't run commands or transfer files, so
    retrying won't help. sandbox_status is terminated or errored."""

    def __init__(
        self,
        *args: object,
        sandbox_status: str,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(*args, code=code, status_code=status_code)
        self.sandbox_status = sandbox_status


class SandboxFileNotFoundError(ClientError):
    """Raised when a file operation names a path the sandbox does not have.

    Distinct from SandboxNotFoundError: the sandbox is alive, the path is not.
    """


class SnapshotNotFoundError(ClientError):
    """Raised when a snapshot does not exist, was deleted, has expired, or belongs
    to another sandbox group."""


class SnapshotNotReadyError(ClientError):
    """Raised when a snapshot is still creating (on delete) or is not available
    to start a sandbox from (on create with snapshot_id). code is
    snapshot_creating or snapshot_not_available."""


class SnapshotPlanMismatchError(ClientError):
    """Raised when a sandbox create names a runtime source snapshot captured on
    a different plan. code is snapshot_plan_mismatch."""


class SandboxGroupDefaultNotDeletableError(ClientError):
    """Raised when a delete names the workspace's default sandbox group. Make
    another group the default first with set_default_group. code is
    default_sandbox_group_not_deletable."""


class SandboxGroupSuspendedError(ClientError):
    """Raised when the sandbox group is suspended. code is
    sandbox_group_suspended."""


class PortNotExposedError(ClientError):
    """Raised when a port is not exposed on the sandbox. code is
    port_not_exposed."""


class PortLimitExceededError(ClientError):
    """Raised when the sandbox already exposes as many ports as it can. Hide a
    port before you expose another. code is port_limit_exceeded.

    limit is the maximum number of ports a sandbox can expose, and usage is the
    number of ports the sandbox exposes. Either is None when the API did not
    send it.
    """

    def __init__(
        self,
        *args: object,
        limit: int | None = None,
        usage: int | None = None,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(*args, code=code, status_code=status_code)
        self.limit = limit
        self.usage = usage


class ImageNotFoundError(ClientError):
    """Raised when an image does not exist or belongs to another sandbox group."""


class ImageNotReadyError(ClientError):
    """Raised when a sandbox create names an image that has not succeeded, whether
    still in progress or failed."""


class ImageInUseError(ClientError):
    """Raised when a delete names an image that sandboxes or snapshots still
    use. The message names them. code is image_in_use."""


class CredentialNotFoundError(ClientError):
    """Raised when a credential, or the sandbox group it is addressed through,
    does not exist. restore also raises it for a version_id the credential
    does not retain."""


# Deprecated aliases from when images were called builds.
BuildNotFoundError = ImageNotFoundError
BuildNotReadyError = ImageNotReadyError


class SandboxDownloadError(RenderError):
    """Raised when a download cannot be written to disk safely: a truncated
    archive, an entry that escapes the destination, or a response encoding the
    SDK cannot decode."""


class SandboxExecError(RenderError):
    """Raised when an exec stream ends abnormally: no terminal event, an
    unknown event type, or unparseable event data."""


class SandboxSessionUnsupportedError(SandboxExecError):
    """Raised by spawn when the sandbox runs a server too old for exec sessions.

    A sandbox keeps the server it booted with, so create a new sandbox to use
    spawn. exec still works on this one.
    """


class SandboxExecStreamError(RenderError):
    """Raised when an exec stream delivers a terminal error event.

    Carries the in-stream status and message reported by the sandbox.
    """

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class SandboxNotRunningError(RenderError):
    """Raised while waiting for a sandbox to be running when it reaches a status
    it can't run from: errored, terminated, suspending, or suspended. The
    sandbox is left as it is."""

    def __init__(self, message: str, *, sandbox_id: str, sandbox_status: str) -> None:
        super().__init__(message)
        self.sandbox_id = sandbox_id
        self.sandbox_status = sandbox_status


class SnapshotFailedError(RenderError):
    """Raised while waiting for a snapshot to be available when its capture
    fails. snapshot_error is the reason the API reports, if any."""

    def __init__(
        self, message: str, *, snapshot_id: str, snapshot_error: str | None
    ) -> None:
        super().__init__(message)
        self.snapshot_id = snapshot_id
        self.snapshot_error = snapshot_error


class ImageFailedError(RenderError):
    """Raised while waiting for an image to be ready when its import fails.
    failure_reason is the reason the API reports, if any."""

    def __init__(
        self, message: str, *, image_id: str, failure_reason: str | None
    ) -> None:
        super().__init__(message)
        self.image_id = image_id
        self.failure_reason = failure_reason


class SandboxWaitTimeoutError(RenderTimeoutError):
    """Raised when a sandbox is not running before the wait times out.

    The sandbox is left as it is and may still become running. last_status is
    None if no status check finished in time.
    """

    def __init__(
        self,
        message: str,
        *,
        sandbox_id: str,
        timeout_seconds: float,
        last_status: str | None,
    ) -> None:
        super().__init__(message)
        self.sandbox_id = sandbox_id
        self.timeout_seconds = timeout_seconds
        self.last_status = last_status


class SnapshotWaitTimeoutError(RenderTimeoutError):
    """Raised when a snapshot is not available before the wait times out.

    It may still become available. last_status is None if no status check
    finished in time.
    """

    def __init__(
        self,
        message: str,
        *,
        snapshot_id: str,
        timeout_seconds: float,
        last_status: str | None,
    ) -> None:
        super().__init__(message)
        self.snapshot_id = snapshot_id
        self.timeout_seconds = timeout_seconds
        self.last_status = last_status


class ImageWaitTimeoutError(RenderTimeoutError):
    """Raised when an image is not ready before the wait times out.

    The import keeps running and may still succeed. last_status is None if no
    status check finished in time.
    """

    def __init__(
        self,
        message: str,
        *,
        image_id: str,
        timeout_seconds: float,
        last_status: str | None,
    ) -> None:
        super().__init__(message)
        self.image_id = image_id
        self.timeout_seconds = timeout_seconds
        self.last_status = last_status


class SandboxCreateWaitError(RenderError):
    """Raised by create(wait=...) when it created the sandbox but the wait for it
    to be running failed.

    The sandbox still exists and is billed until it ends, so call
    terminate(sandbox_id) if you don't want it. cause, also set as __cause__, is
    the error the wait raised, such as SandboxNotRunningError,
    SandboxWaitTimeoutError, or a request error.

    Cancelling the task or interrupting the process is not wrapped, because
    that would break cancellation. That includes the timeout of
    asyncio.wait_for, so bound the wait with
    SandboxWaitOptions(timeout_seconds=...) instead. To keep the id through a
    cancel, call create without wait and then wait_until_running.
    """

    def __init__(self, message: str, *, sandbox_id: str, cause: Exception) -> None:
        super().__init__(message)
        self.sandbox_id = sandbox_id
        self.cause = cause


class SnapshotCreateWaitError(RenderError):
    """Raised by snapshots.create(wait=...) when it created the snapshot but the
    wait for it to be available failed.

    The snapshot still exists, so delete it with snapshot_id and
    sandbox_group_id if you don't want it. Deleting raises SnapshotNotReadyError
    while the capture is still running. cause, also set as __cause__, is the
    error the wait raised, such as SnapshotFailedError,
    SnapshotWaitTimeoutError, or a request error. Cancelling the task or
    interrupting the process is not wrapped, and that includes the timeout of
    asyncio.wait_for, so bound the wait with
    SandboxWaitOptions(timeout_seconds=...) instead.
    """

    def __init__(
        self,
        message: str,
        *,
        snapshot_id: str,
        sandbox_group_id: str,
        cause: Exception,
    ) -> None:
        super().__init__(message)
        self.snapshot_id = snapshot_id
        self.sandbox_group_id = sandbox_group_id
        self.cause = cause
