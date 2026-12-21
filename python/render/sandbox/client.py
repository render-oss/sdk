"""High-level client for creating and operating Render sandboxes."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import shlex
import stat as stat_module
import warnings
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from render.client.errors import RenderError
from render.public_api.types import UNSET, Unset
from render.sandbox import _wait
from render.sandbox.api import SandboxApi
from render.sandbox.errors import (
    ImageWaitTimeoutError,
    SandboxCreateWaitError,
    SandboxWaitTimeoutError,
    SnapshotCreateWaitError,
    SnapshotWaitTimeoutError,
)
from render.sandbox.files import normalize_remote_path
from render.sandbox.process import OutputCallback, SandboxProcess
from render.sandbox.types import (
    Credential,
    CredentialInjection,
    CredentialVersion,
    ExposedPort,
    Image,
    ImageList,
    NetworkPolicy,
    RegistryCredentials,
    Sandbox,
    SandboxExecEvent,
    SandboxExecExit,
    SandboxExecOutput,
    SandboxFileStat,
    SandboxGroup,
    SandboxGroupList,
    SandboxList,
    SandboxPlan,
    SandboxWaitOptions,
    SharedFilesystemMount,
    Snapshot,
    SnapshotList,
)

if TYPE_CHECKING:
    from render.public_api.client import AuthenticatedClient, Client

# The format of an image ID; create(image=...) treats anything else as a name.
_IMAGE_ID_PATTERN = re.compile(r"sbb-[0-9a-v]{20}")

# Aliased at module scope so annotations in CredentialClient resolve the
# builtin list, not the CredentialClient.list method that shadows it.
_FileNameList = list[str]
_CredentialList = list[Credential]
_ExposedPortList = list[ExposedPort]
_CredentialVersionList = list[CredentialVersion]


def _quote_file_path(path: str) -> str:
    if not path or "\0" in path:
        raise ValueError("path must be non-empty and contain no null bytes")
    return shlex.quote(path)


class SandboxClient:
    """High-level client for creating and operating Render sandboxes."""

    def __init__(
        self,
        client: AuthenticatedClient | Client,
        default_owner_id: str | None = None,
        default_region: str | None = None,
    ):
        self.client = client
        self.api = SandboxApi(client)
        self.snapshots = SnapshotClient(self)
        self.ports = PortClient(self)
        self.images = ImageClient(self)
        self.builds = BuildClient(self)
        self.credentials = CredentialClient(self)
        self._default_owner_id = default_owner_id
        self._default_region = default_region

    def _resolve_owner_id(self, owner_id: str | None) -> str:
        resolved = owner_id or self._default_owner_id
        if not resolved:
            raise RenderError(
                "owner_id is required. Provide it as a parameter or set the RENDER_WORKSPACE_ID environment variable."
            )
        return resolved

    def _optional_owner_id(self, owner_id: str | None) -> str | Unset:
        return owner_id or self._default_owner_id or UNSET

    async def create(
        self,
        *,
        owner_id: str | None = None,
        name: str | None = None,
        plan: SandboxPlan | str | None = None,
        timeout_seconds: int | None = None,
        idle_timeout_seconds: int | None = None,
        network_policy: NetworkPolicy | str | None = None,
        region: str | None = None,
        env: dict[str, str] | None = None,
        snapshot_id: str | None = None,
        snapshot_name: str | None = None,
        image: str | None = None,
        build_id: str | None = None,
        build_name: str | None = None,
        sandbox_group_id: str | None = None,
        expose_ports: Sequence[int] | None = None,
        shared_filesystems: Sequence[SharedFilesystemMount] | None = None,
        wait: bool | SandboxWaitOptions = False,
    ) -> Sandbox:
        """Creates a sandbox and returns its initial state.

        All parameters are optional. Unspecified fields fall back to the
        workspace defaults enforced by the API (plan 1c-2g, 24-hour lifetime,
        15-minute idle timeout, workspace default region and network policy).
        Set timeout_seconds to 0 to disable the lifetime limit.
        Set idle_timeout_seconds to 0 to disable automatic idle suspension.
        sandbox_group_id defaults to the workspace's default group. The group
        determines placement; region is accepted for compatibility and ignored.

        name is a label for the sandbox, like ``my-agent``. Names aren't
        unique, so use the sandbox ID to address it. At most 64 characters,
        and it can't start with ``sbx-``.

        network_policy is a NetworkPolicy, or a policy type string as a
        shorthand for one without rules. To restrict outbound traffic to
        specific destinations, pass
        NetworkPolicy(type="allow-list", rules=[EgressRule(domain=...)]).

        snapshot_id starts the sandbox from that snapshot; snapshot_name starts
        it from the available snapshot that name currently resolves to in the
        sandbox group. The two parameters are mutually exclusive. For a runtime
        snapshot, plan must match the snapshot's plan.

        image starts the sandbox from an image imported with images.import_
        instead of the base image. An image ID (``sbb-`` and 20 characters,
        like ``sbb-cph1rs3idesc73a2b2mg``) pins that version; any other value
        is a name and uses the newest succeeded version with that name in the
        sandbox group. image is mutually exclusive with the snapshot
        parameters. build_id and build_name are deprecated aliases for image.

        expose_ports lists the ports to make reachable from the internet when
        the sandbox starts, at most 10. Each port gets a public URL, which the
        returned sandbox lists in exposed_ports. Use ports to change them
        later.

        shared_filesystems mounts workspace shared filesystems by name, like
        ``[SharedFilesystemMount(name="data", mount_path="/data")]``. The first
        sandbox to use a name creates the filesystem, and later sandboxes in the
        workspace that use the same name share it. Set ``read_only=True`` on a
        mount to prevent writes from this sandbox.
        Shared filesystems are currently in alpha and the API is subject to change.

        wait returns the sandbox only once it is running, as wait_until_running
        does. True uses the default wait; a SandboxWaitOptions sets its timeout
        and interval. The wait starts after the create request returns.

        To bound the wait, set SandboxWaitOptions(timeout_seconds=...). Don't
        wrap create(wait=...) in asyncio.wait_for: its timeout cancels the task,
        and a cancelled create loses the new sandbox's ID.

        Raises:
            SnapshotNotFoundError: The snapshot ID or name does not resolve.
            SnapshotNotReadyError: The snapshot is not available.
            SnapshotPlanMismatchError: plan does not match a runtime snapshot's
                plan.
            ImageNotFoundError: The group has no image with that ID or name.
            ImageNotReadyError: The image has not succeeded.
            SandboxGroupSuspendedError: The sandbox group is suspended.
            ValueError: Mutually exclusive parameters are combined, such as an
                image and a snapshot, or the wait options are invalid. Raised
                before the create request.
            SandboxCreateWaitError: wait is set and the wait fails, including on
                a request error during the wait, which becomes its cause. It
                carries the new sandbox's ID, so you can terminate it.
        """
        if snapshot_id is not None and snapshot_name is not None:
            raise ValueError("snapshot_id and snapshot_name are mutually exclusive")
        if build_id is not None or build_name is not None:
            warnings.warn(
                "build_id and build_name are deprecated; use image",
                DeprecationWarning,
                stacklevel=2,
            )
        image_refs = [ref for ref in (image, build_id, build_name) if ref is not None]
        if len(image_refs) > 1:
            raise ValueError("image, build_id and build_name are mutually exclusive")
        if image_refs and (snapshot_id is not None or snapshot_name is not None):
            raise ValueError("an image and a snapshot are mutually exclusive")
        image_id = build_id
        image_name = build_name
        if image is not None:
            if _IMAGE_ID_PATTERN.fullmatch(image):
                image_id = image
            else:
                image_name = image
        wait_settings = _wait.resolve_create_wait(
            wait, _wait.DEFAULT_SANDBOX_TIMEOUT_SECONDS
        )
        resolved_owner_id = self._resolve_owner_id(owner_id)
        resolved_region = region or self._default_region
        sandbox = await self.api.create(
            owner_id=resolved_owner_id,
            plan=plan,
            timeout_seconds=timeout_seconds,
            idle_timeout_seconds=idle_timeout_seconds,
            network_policy=network_policy,
            region=resolved_region,
            env=env,
            snapshot_id=snapshot_id,
            snapshot_name=snapshot_name,
            image_id=image_id,
            image_name=image_name,
            sandbox_group_id=sandbox_group_id,
            name=name,
            expose_ports=expose_ports,
            shared_filesystems=shared_filesystems,
        )
        if wait_settings is None:
            return sandbox
        # The sandbox exists from here on, so every failure must give the
        # caller its id.
        try:
            return _wait.running_sandbox(sandbox) or await self.wait_until_running(
                sandbox.id,
                timeout_seconds=wait_settings.timeout_seconds,
                interval_seconds=wait_settings.interval_seconds,
                owner_id=resolved_owner_id,
            )
        except asyncio.CancelledError:
            # The caller never gets the id, so nobody else can terminate it.
            with contextlib.suppress(Exception):
                await self.terminate(sandbox.id, owner_id=resolved_owner_id)
            raise
        except Exception as exc:
            raise SandboxCreateWaitError(
                f"created sandbox {sandbox.id}, but it is not running: {exc}",
                sandbox_id=sandbox.id,
                cause=exc,
            ) from exc

    async def wait_until_running(
        self,
        sandbox_id: str,
        *,
        timeout_seconds: float = _wait.DEFAULT_SANDBOX_TIMEOUT_SECONDS,
        interval_seconds: float = _wait.DEFAULT_INTERVAL_SECONDS,
        owner_id: str | None = None,
    ) -> Sandbox:
        """Waits until the sandbox is running, so it can run commands, and returns it.

        Checks the status every interval_seconds for the first 2 seconds, then
        doubles the delay after each check, up to 2 seconds or interval_seconds,
        whichever is longer. timeout_seconds bounds the whole wait, including
        status checks. Neither SandboxNotRunningError nor SandboxWaitTimeoutError
        terminates the sandbox.

        Raises:
            SandboxNotRunningError: The sandbox is errored, terminated,
                suspending, or suspended.
            SandboxWaitTimeoutError: The sandbox is not running after
                timeout_seconds.
            SandboxNotFoundError: A status check finds no sandbox.
            ValueError: timeout_seconds or interval_seconds is invalid.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)

        def timeout_error(last: Sandbox | None) -> SandboxWaitTimeoutError:
            return SandboxWaitTimeoutError(
                f"timed out waiting for sandbox {sandbox_id} to be running",
                sandbox_id=sandbox_id,
                timeout_seconds=timeout_seconds,
                last_status=last.status if last else None,
            )

        return await _wait.apoll_until(
            lambda: self.api.get(sandbox_id, resolved_owner_id),
            _wait.running_sandbox,
            timeout_seconds=timeout_seconds,
            interval_seconds=interval_seconds,
            timeout_error=timeout_error,
            fixed_interval_seconds=_wait.SANDBOX_FIXED_PERIOD_SECONDS,
        )

    async def from_id(self, sandbox_id: str, *, owner_id: str | None = None) -> Sandbox:
        """Reconnects to an existing sandbox by ID.

        Raises:
            SandboxNotFoundError: The sandbox does not exist or has been
                terminated.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)
        return await self.api.get(sandbox_id, resolved_owner_id)

    async def list(
        self,
        *,
        owner_id: str | None = None,
        status: str | Sequence[str] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sandbox_group_id: str | None = None,
        name: str | None = None,
    ) -> SandboxList:
        """Lists the sandboxes in a workspace.

        status filters by sandbox status, one or a sequence of them (each one
        of creating, running, suspended, resuming, errored, terminated). limit
        is capped at 100 by the API. name returns only sandboxes with exactly
        that name; names aren't unique, so it can match several.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)
        return await self.api.list(
            resolved_owner_id, status, cursor, limit, sandbox_group_id, name
        )

    async def list_groups(
        self,
        *,
        owner_id: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> SandboxGroupList:
        """Lists the sandbox groups a workspace owns.

        Omit cursor and limit to return all groups. When paging, continue
        until the page is empty. next_cursor carries the last entry's cursor,
        or None when the page is empty.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)
        return await self.api.list_groups(resolved_owner_id, cursor, limit)

    async def create_group(
        self,
        name: str,
        *,
        owner_id: str | None = None,
        region: str | None = None,
        environment_id: str | None = None,
    ) -> SandboxGroup:
        """Creates a sandbox group within the workspace's group count limit.

        Creating a group in a protected environment requires an admin.

        Args:
            owner_id: The workspace. Defaults to the client's workspace.
            region: The region. Defaults to Oregon.
            environment_id: The environment, or None for no environment.

        Raises:
            ClientError: The API rejects the group, for example because the
                environment is protected and the caller is not an admin.
        """
        return await self.api.create_group(
            self._resolve_owner_id(owner_id), name, region, environment_id
        )

    async def get_group(self, sandbox_group_id: str) -> SandboxGroup:
        """Retrieves a sandbox group by ID."""
        return await self.api.get_group(sandbox_group_id)

    async def update_group(
        self, sandbox_group_id: str, *, concurrency_limit: int
    ) -> SandboxGroup:
        """Sets the group's concurrency limit and returns the group.

        The returned limit is the effective one, after Render's cap.
        """
        return await self.api.update_group(sandbox_group_id, concurrency_limit)

    async def delete_group(self, sandbox_group_id: str) -> None:
        """Deletes a group and terminates its sandboxes.

        Its snapshots and credentials are deleted shortly after.

        Raises:
            SandboxGroupDefaultNotDeletableError: The group is the workspace's
                default. Make another group the default first with
                set_default_group.
            SandboxGroupSuspendedError: The group is suspended.
        """
        await self.api.delete_group(sandbox_group_id)

    async def set_default_group(self, sandbox_group_id: str) -> SandboxGroup:
        """Makes a group the workspace's default.

        Setting the current default returns it unchanged.

        Raises:
            SandboxGroupSuspendedError: The group is suspended.
        """
        return await self.api.set_default_group(sandbox_group_id)

    async def set_group_environment(
        self, sandbox_group_id: str, environment_id: str | None
    ) -> SandboxGroup:
        """Sets the environment a sandbox group belongs to.

        A group belongs to at most one environment, so setting a new one
        replaces the old one. Changing the environment of a group in a protected
        environment, or setting a protected environment, requires an admin.

        Args:
            environment_id: The environment, or None to clear it.

        Raises:
            ClientError: The group or environment does not exist, or a
                protected environment is involved and the caller is not an
                admin.
            ValueError: environment_id is empty.
        """
        if environment_id == "":
            raise ValueError("environment_id must not be empty; pass None to clear it")
        if environment_id is not None:
            await self.api.add_group_to_environment(sandbox_group_id, environment_id)
            return await self.api.get_group(sandbox_group_id)

        group = await self.api.get_group(sandbox_group_id)
        if group.environment_id is None:
            return group

        await self.api.remove_group_from_environment(
            sandbox_group_id, group.environment_id
        )
        return await self.api.get_group(sandbox_group_id)

    async def terminate(self, sandbox_id: str, *, owner_id: str | None = None) -> None:
        """Terminates a sandbox. Succeeds if the sandbox is already terminated.

        Raises:
            SandboxNotFoundError: The sandbox ID was never valid.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)
        await self.api.terminate(sandbox_id, resolved_owner_id)

    async def suspend(self, sandbox_id: str, *, owner_id: str | None = None) -> None:
        """Starts suspending a running sandbox.

        Returns once the suspension starts, and also if the sandbox is already
        suspending or suspended. Retrieve the sandbox with from_id() until its
        status is suspended. Open commands and connections end. The next
        connection resumes the sandbox.

        Raises:
            ClientError: With code sandbox_not_running if the sandbox is not
                running.
            SandboxNotFoundError: The sandbox ID was never valid.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)
        await self.api.suspend(sandbox_id, resolved_owner_id)

    async def copy_to(
        self,
        sandbox_id: str,
        local_path: str | os.PathLike[str],
        remote_path: str,
        *,
        owner_id: str | None = None,
    ) -> None:
        """Copies a local file or directory into the sandbox at remote_path.

        A relative remote_path resolves under the sandbox's home directory and
        an absolute one addresses the filesystem, as scp does. The path is
        normalized before it is sent, so a trailing slash or a redundant
        separator is accepted rather than rejected by the sandbox.

        A file is uploaded as raw bytes. A directory is streamed as an archive
        that the sandbox extracts at remote_path: names are relative to
        local_path, symlinks are stored rather than followed, and sockets,
        fifos and other special files are skipped.

        Raises:
            SandboxNotFoundError: The sandbox does not exist.
            SandboxEndedError: The sandbox is terminated or errored.
            ValueError: local_path is a socket, fifo, or other special file.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)
        await self.api.upload(sandbox_id, local_path, remote_path, resolved_owner_id)

    async def _file_command(
        self, sandbox_id: str, command: str, owner_id: str | None
    ) -> str:
        stdout = ""
        stderr = ""
        exit_code = None
        async for event in self.exec(sandbox_id, command, owner_id=owner_id):
            if isinstance(event, SandboxExecOutput):
                if event.stream == "stderr":
                    stderr += event.data
                else:
                    stdout += event.data
            elif isinstance(event, SandboxExecExit):
                exit_code = event.exit_code
        if exit_code != 0:
            raise RenderError(
                f"Sandbox file operation failed (exit code {exit_code}): {stderr.strip()}"
            )
        return stdout

    async def stat(
        self, sandbox_id: str, path: str, *, owner_id: str | None = None
    ) -> SandboxFileStat:
        """Returns metadata without following the final symlink, including broken links.

        Runs GNU stat through exec. Relative paths resolve in exec's initial
        working directory. Trailing slashes are ignored so they do not cause
        the final symlink to be followed.

        Raises:
            ValueError: path is empty or contains a null byte.
            RenderError: stat fails or returns malformed metadata.
            SandboxNotFoundError: The sandbox does not exist.
            SandboxEndedError: The sandbox is terminated or errored.
            SandboxExecStreamError: The sandbox reports a terminal error.
            SandboxExecError: The exec stream ends abnormally.
        """
        _quote_file_path(path)
        path = path.rstrip("/") or "/"
        # GNU stat treats a bare dash as stdin even after --.
        quoted = _quote_file_path(path if path.startswith("/") else "./" + path)
        output = await self._file_command(
            sandbox_id, f"stat --printf='%f %s %Y' -- {quoted}", owner_id
        )
        try:
            mode_text, size_text, modified_text = output.split()
            mode = int(mode_text, 16)
            size = int(size_text)
            modified_at = datetime.fromtimestamp(int(modified_text), timezone.utc)
            if size < 0 or mode < 0 or mode > 0xFFFF:
                raise ValueError("invalid file metadata")
        except (ValueError, OverflowError, OSError) as exc:
            raise RenderError("Sandbox stat returned malformed metadata") from exc
        kind = "other"
        if stat_module.S_ISREG(mode):
            kind = "file"
        elif stat_module.S_ISDIR(mode):
            kind = "directory"
        elif stat_module.S_ISLNK(mode):
            kind = "symlink"
        return SandboxFileStat(type=kind, size=size, mode=mode, modified_at=modified_at)

    async def listdir(
        self, sandbox_id: str, path: str, *, owner_id: str | None = None
    ) -> _FileNameList:
        """Lists immediate entry names, including hidden entries, in unspecified order.

        Runs GNU find through exec. The path must name a directory; a symlink
        to a directory is followed. Relative paths resolve in exec's initial
        working directory. Names containing newlines are preserved.

        Raises:
            ValueError: path is empty or contains a null byte.
            RenderError: listing fails or returns malformed output.
            SandboxNotFoundError: The sandbox does not exist.
            SandboxEndedError: The sandbox is terminated or errored.
            SandboxExecStreamError: The sandbox reports a terminal error.
            SandboxExecError: The exec stream ends abnormally.
        """
        _quote_file_path(path)
        # Prefix relative paths so find cannot interpret one as an expression.
        quoted = _quote_file_path(path if path.startswith("/") else "./" + path)
        command = (
            f"if [ -d {quoted} ]; then "
            f"find -H {quoted} -mindepth 1 -maxdepth 1 -printf '%f\\0'; "
            "else printf '%s\\n' 'Not a directory' >&2; exit 1; fi"
        )
        output = await self._file_command(sandbox_id, command, owner_id)
        if not output:
            return []
        if not output.endswith("\0"):
            raise RenderError("Sandbox listdir returned malformed output")
        return output[:-1].split("\0")

    async def rename(
        self,
        sandbox_id: str,
        source: str,
        destination: str,
        *,
        owner_id: str | None = None,
    ) -> None:
        """Moves a path to the exact destination, replacing a compatible existing path.

        Runs GNU mv -T through exec. An existing destination directory is not
        treated as a container. Parent directories must exist. Relative paths
        resolve in exec's initial working directory. Cross-filesystem moves
        may copy then remove the source and are not atomic.

        Raises:
            ValueError: either path is empty or contains a null byte.
            RenderError: the move fails, including its stderr.
            SandboxNotFoundError: The sandbox does not exist.
            SandboxEndedError: The sandbox is terminated or errored.
            SandboxExecStreamError: The sandbox reports a terminal error.
            SandboxExecError: The exec stream ends abnormally.
        """
        command = f"mv -T -- {_quote_file_path(source)} {_quote_file_path(destination)}"
        await self._file_command(sandbox_id, command, owner_id)

    async def rm(
        self,
        sandbox_id: str,
        path: str,
        *,
        recursive: bool = False,
        owner_id: str | None = None,
    ) -> None:
        """Removes a file, or a directory and its contents when recursive is True.

        Runs rm through exec and waits for it to finish. Paths are literal, with
        relative paths resolved in exec's initial working directory. Missing
        paths fail. Directories require recursive=True. Removal is not atomic:
        an error can leave a directory partially removed.

        Raises:
            ValueError: path is empty or contains a null byte.
            RenderError: rm exits unsuccessfully, including its stderr.
            SandboxNotFoundError: The sandbox does not exist.
            SandboxEndedError: The sandbox is terminated or errored.
            SandboxExecStreamError: The sandbox reports a terminal error.
            SandboxExecError: The exec stream ends abnormally.
        """
        if not path or "\0" in path:
            raise ValueError("path must be non-empty and contain no null bytes")
        command = "rm " + ("-r " if recursive else "") + "-- " + shlex.quote(path)
        stderr = ""
        async for event in self.exec(sandbox_id, command, owner_id=owner_id):
            if isinstance(event, SandboxExecOutput) and event.stream == "stderr":
                stderr += event.data
            elif isinstance(event, SandboxExecExit) and event.exit_code != 0:
                raise RenderError(
                    f"Failed to remove sandbox path {path!r} "
                    f"(exit code {event.exit_code}): {stderr.strip()}"
                )

    def exec(
        self,
        sandbox_id: str,
        command: str,
        *,
        owner_id: str | None = None,
    ) -> AsyncIterator[SandboxExecEvent]:
        """Runs a command in a sandbox and streams its output.

        command is passed to ``bash -c`` in the sandbox. Yields
        SandboxExecOutput chunks as they arrive and a final SandboxExecExit.
        A non-zero exit code is reported via SandboxExecExit, not an exception.

        Raises:
            SandboxNotFoundError: The sandbox does not exist.
            SandboxEndedError: The sandbox is terminated or errored.
            SandboxExecStreamError: The sandbox reports a terminal error.
            SandboxExecError: The stream has a malformed or unknown event, or
                ends without an exit event.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)
        return self.api.exec_stream(sandbox_id, command, resolved_owner_id)

    async def spawn(
        self,
        sandbox_id: str,
        command: str,
        *,
        on_stdout: OutputCallback | None = None,
        on_stderr: OutputCallback | None = None,
        owner_id: str | None = None,
    ) -> SandboxProcess:
        """Start a command in a sandbox and return a handle to write its stdin.

        command is passed to ``bash -c`` in the sandbox. Returns once the
        command is running, with its execution ID in the handle's id. Write
        stdin with send_stdin and close_stdin, signal the process with kill,
        and get the exit code and all of the output with wait::

            async with await client.sandboxes.spawn(sandbox_id, "cat") as proc:
                await proc.send_stdin("hello\\n")
                await proc.close_stdin()
                result = await proc.wait()

        on_stdout and on_stderr must be synchronous callbacks. They receive
        the raw bytes of each chunk as it arrives.
        The callbacks run on the task that reads the connection, so a slow
        callback holds up the rest of the output.
        Async callbacks raise TypeError before the command starts. If a
        callback returns an awaitable, wait raises TypeError.

        Closing the handle, or leaving its ``async with`` block, kills the
        process if it is still running. If the connection drops instead, the
        process keeps running and its stdin closes after one minute; stop it
        with the sandbox's stop execution endpoint and the handle's id.
        Raises SandboxSessionUnsupportedError if the sandbox booted before
        sandboxes supported spawn; create a new sandbox to use it.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)
        return await self.api.spawn(
            sandbox_id,
            command,
            resolved_owner_id,
            on_stdout=on_stdout,
            on_stderr=on_stderr,
        )

    async def copy_from(
        self,
        sandbox_id: str,
        remote_path: str,
        local_path: str | os.PathLike[str],
        *,
        owner_id: str | None = None,
    ) -> str:
        """Copies a file or directory out of a sandbox and returns the path written.

        A directory is extracted under local_path. A file is written to
        local_path, or into it under the name the sandbox suggests when
        local_path is an existing directory. remote_path is cleaned before it
        is sent, since the API rejects a path carrying "." , ".." or redundant
        separators. Directory extraction is not atomic and may leave partial
        contents after a failure.

        Raises:
            SandboxNotFoundError: The sandbox does not exist.
            SandboxEndedError: The sandbox is terminated or errored.
            SandboxFileNotFoundError: The sandbox has no such path.
            SandboxDownloadError: The response is unsafe, or the download
                cannot be written or extracted locally.
        """
        resolved_owner_id = self._resolve_owner_id(owner_id)
        return await self.api.download_file(
            sandbox_id,
            normalize_remote_path(remote_path),
            os.fspath(local_path),
            resolved_owner_id,
        )


class SnapshotClient:
    """Snapshots of sandboxes, accessed via ``SandboxClient.snapshots``."""

    def __init__(self, sandboxes: SandboxClient):
        self._sandboxes = sandboxes

    async def create(
        self,
        sandbox_id: str,
        *,
        kind: str | None = None,
        name: str | None = None,
        ttl_seconds: int | None = None,
        owner_id: str | None = None,
        wait: bool | SandboxWaitOptions = False,
    ) -> Snapshot:
        """Captures a snapshot of a running sandbox.

        kind is filesystem (the writable filesystem) or runtime (also memory and
        CPU state). name is case sensitive and can be reused within a sandbox
        group. ttl_seconds is the number of seconds the snapshot lives after its
        last use; each sandbox you create from it starts the time again. Set
        ttl_seconds to 0 to keep the snapshot until you delete it. Omit it for
        Render's default snapshot lifetime. The snapshot is returned in
        status creating; call wait_until_available to wait for it.

        wait returns the snapshot only once it is available, as
        wait_until_available does. True uses the default wait; a
        SandboxWaitOptions sets its timeout and interval.

        To bound the wait, set SandboxWaitOptions(timeout_seconds=...). Don't
        wrap create(wait=...) in asyncio.wait_for: its timeout cancels the task,
        and a cancelled create loses the new snapshot's IDs.

        Raises:
            SandboxNotFoundError: The sandbox does not exist.
            ClientError: With code sandbox_not_running if the sandbox is not
                running.
            ValueError: The wait options are invalid. Raised before the create
                request.
            SnapshotCreateWaitError: wait is set and the wait fails, including
                on a request error during the wait, which becomes its cause. It
                carries the new snapshot's IDs.
        """
        wait_settings = _wait.resolve_create_wait(
            wait, _wait.DEFAULT_SNAPSHOT_TIMEOUT_SECONDS
        )
        snapshot = await self._sandboxes.api.create_snapshot(
            sandbox_id,
            kind,
            name,
            ttl_seconds,
            self._sandboxes._optional_owner_id(owner_id),
        )
        if wait_settings is None:
            return snapshot
        # The snapshot exists from here on, so every failure must give the
        # caller its ids.
        try:
            available = _wait.available_snapshot(snapshot)
            return available or await self.wait_until_available(
                sandbox_group_id=snapshot.sandbox_group_id,
                snapshot_id=snapshot.id,
                timeout_seconds=wait_settings.timeout_seconds,
                interval_seconds=wait_settings.interval_seconds,
                owner_id=owner_id,
            )
        except Exception as exc:
            raise SnapshotCreateWaitError(
                f"created snapshot {snapshot.id}, but it is not available: {exc}",
                snapshot_id=snapshot.id,
                sandbox_group_id=snapshot.sandbox_group_id,
                cause=exc,
            ) from exc

    async def from_id(
        self,
        *,
        sandbox_group_id: str,
        snapshot_id: str,
        owner_id: str | None = None,
    ) -> Snapshot:
        """Retrieves a snapshot by ID.

        Raises:
            SnapshotNotFoundError: The snapshot does not exist, was deleted, has
                expired, or belongs to another sandbox group.
        """
        return await self._sandboxes.api.get_snapshot(
            sandbox_group_id, snapshot_id, self._sandboxes._optional_owner_id(owner_id)
        )

    async def wait_until_available(
        self,
        *,
        sandbox_group_id: str,
        snapshot_id: str,
        timeout_seconds: float = _wait.DEFAULT_SNAPSHOT_TIMEOUT_SECONDS,
        interval_seconds: float = _wait.DEFAULT_INTERVAL_SECONDS,
        owner_id: str | None = None,
    ) -> Snapshot:
        """Waits until the snapshot is available, so sandboxes can start from it.

        Checks the status every interval_seconds, doubling the delay after each
        check up to 2 seconds. timeout_seconds bounds the whole wait, including
        status checks.

        Raises:
            SnapshotFailedError: The capture fails. It carries the API's reason.
            SnapshotWaitTimeoutError: The snapshot is not available after
                timeout_seconds.
            SnapshotNotFoundError: A status check finds no snapshot, for example
                because it was deleted.
            ValueError: timeout_seconds or interval_seconds is invalid.
        """
        resolved_owner_id = self._sandboxes._optional_owner_id(owner_id)

        def timeout_error(last: Snapshot | None) -> SnapshotWaitTimeoutError:
            return SnapshotWaitTimeoutError(
                f"timed out waiting for snapshot {snapshot_id} to be available",
                snapshot_id=snapshot_id,
                timeout_seconds=timeout_seconds,
                last_status=last.status if last else None,
            )

        return await _wait.apoll_until(
            lambda: self._sandboxes.api.get_snapshot(
                sandbox_group_id, snapshot_id, resolved_owner_id
            ),
            _wait.available_snapshot,
            timeout_seconds=timeout_seconds,
            interval_seconds=interval_seconds,
            timeout_error=timeout_error,
        )

    async def list(
        self,
        *,
        sandbox_group_id: str,
        status: str | Sequence[str] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        owner_id: str | None = None,
    ) -> SnapshotList:
        """Lists the snapshots in a sandbox group, newest first.

        Deleted and expired snapshots are omitted. status filters by snapshot
        status, one or a sequence of them (each one of creating, available,
        failed). limit is capped at 100 by the API.
        """
        resolved_owner_id = self._sandboxes._resolve_owner_id(owner_id)
        return await self._sandboxes.api.list_snapshots(
            resolved_owner_id, sandbox_group_id, status, cursor, limit
        )

    async def delete(
        self,
        *,
        sandbox_group_id: str,
        snapshot_id: str,
        owner_id: str | None = None,
    ) -> None:
        """Deletes a snapshot.

        Deleting an already-deleted or expired snapshot succeeds.

        Raises:
            SnapshotNotFoundError: The snapshot never existed.
            SnapshotNotReadyError: The snapshot is still creating.
        """
        await self._sandboxes.api.delete_snapshot(
            sandbox_group_id, snapshot_id, self._sandboxes._optional_owner_id(owner_id)
        )


class ImageClient:
    """Images that sandboxes start from, accessed via ``SandboxClient.images``."""

    def __init__(self, sandboxes: SandboxClient):
        self._sandboxes = sandboxes

    async def import_(
        self,
        *,
        sandbox_group_id: str,
        name: str,
        source: str,
        registry_credentials: RegistryCredentials | Mapping[str, str] | None = None,
    ) -> Image:
        """Starts importing an OCI image so sandboxes can start from it.

        source is an image by tag or digest, like
        ``ghcr.io/acme/agent-runtime:v1``. It must be linux/amd64. name
        identifies the image and is reused across its versions, so a sandbox
        created with image=name starts from the newest one that succeeded.
        registry_credentials pulls source from a private registry, as a
        RegistryCredentials or a mapping with username and password keys.

        The image is returned before the import finishes; call
        wait_until_ready to wait for it. Importing a name and digest the group
        already has, or is importing, returns that image instead of starting
        another.

        Raises:
            RateLimitError: The group has too many imports in progress.
        """
        return await self._sandboxes.api.import_image(
            sandbox_group_id, name, source, registry_credentials
        )

    async def from_id(self, *, sandbox_group_id: str, image_id: str) -> Image:
        """Retrieves an image by ID.

        Raises:
            ImageNotFoundError: The image does not exist or belongs to another
                sandbox group.
        """
        return await self._sandboxes.api.get_image(sandbox_group_id, image_id)

    async def delete(self, *, sandbox_group_id: str, image_id: str) -> None:
        """Deletes an image. Deleting an image that was already deleted succeeds.

        Raises:
            ImageNotFoundError: The image does not exist.
            ImageInUseError: Sandboxes or snapshots still use the image.
        """
        await self._sandboxes.api.delete_image(sandbox_group_id, image_id)

    async def list(
        self,
        *,
        sandbox_group_id: str,
        name: str | None = None,
        status: str | Sequence[str] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> ImageList:
        """Lists the images in a sandbox group, newest first.

        Each version of a name is its own image. name returns only versions of
        that image. status filters by import status, one or a sequence of them
        (each one of pending, running, succeeded, failed). limit is capped at
        100 by the API. sandboxes.create(image=name) uses the newest succeeded
        image with that name.
        """
        return await self._sandboxes.api.list_images(
            sandbox_group_id, name, status, cursor, limit
        )

    async def wait_until_ready(
        self,
        *,
        sandbox_group_id: str,
        image_id: str,
        timeout_seconds: float = _wait.DEFAULT_IMAGE_TIMEOUT_SECONDS,
        interval_seconds: float = _wait.DEFAULT_INTERVAL_SECONDS,
    ) -> Image:
        """Waits until the image has succeeded, so sandboxes can start from it.

        Checks the status every interval_seconds, doubling the delay after each
        check up to 2 seconds. timeout_seconds bounds the whole wait, including
        status checks.

        Raises:
            ImageFailedError: The import fails. It carries the API's reason.
            ImageWaitTimeoutError: The image has not succeeded after
                timeout_seconds.
            ImageNotFoundError: A status check finds no image, for example
                because it was deleted.
            ValueError: timeout_seconds or interval_seconds is invalid.
        """

        def timeout_error(last: Image | None) -> ImageWaitTimeoutError:
            return ImageWaitTimeoutError(
                f"timed out waiting for image {image_id} to be ready",
                image_id=image_id,
                timeout_seconds=timeout_seconds,
                last_status=last.status if last else None,
            )

        return await _wait.apoll_until(
            lambda: self._sandboxes.api.get_image(sandbox_group_id, image_id),
            _wait.ready_image,
            timeout_seconds=timeout_seconds,
            interval_seconds=interval_seconds,
            timeout_error=timeout_error,
        )


class BuildClient:
    """Deprecated: use ``SandboxClient.images``."""

    def __init__(self, sandboxes: SandboxClient):
        self._sandboxes = sandboxes

    async def create(
        self,
        *,
        sandbox_group_id: str,
        name: str,
        source_image: str,
        registry_credential: RegistryCredentials | None = None,
    ) -> Image:
        """Deprecated: use images.import_."""
        warnings.warn(
            "builds.create is deprecated; use images.import_",
            DeprecationWarning,
            stacklevel=2,
        )
        return await self._sandboxes.api.import_image(
            sandbox_group_id, name, source_image, registry_credential
        )

    async def from_id(self, *, sandbox_group_id: str, build_id: str) -> Image:
        """Deprecated: use images.from_id."""
        warnings.warn(
            "builds.from_id is deprecated; use images.from_id",
            DeprecationWarning,
            stacklevel=2,
        )
        return await self._sandboxes.api.get_image(sandbox_group_id, build_id)


class PortClient:
    """Ports of a sandbox that are reachable from the internet, accessed via
    ``SandboxClient.ports``."""

    def __init__(self, sandboxes: SandboxClient):
        self._sandboxes = sandboxes

    async def expose(
        self, sandbox_id: str, port: int, *, owner_id: str | None = None
    ) -> ExposedPort:
        """Makes a port of the sandbox reachable from the internet and returns
        its public URL. The URL serves HTTP and WebSocket traffic to whatever
        listens on the port. Exposing a port that is already exposed returns it
        without a change.

        Args:
            port: From 1 to 65535.

        Raises:
            PortLimitExceededError: The sandbox already exposes as many ports
                as it can.
            ClientError: status_code is 404 because the sandbox does not exist.
        """
        return await self._sandboxes.api.expose_port(
            sandbox_id, port, self._sandboxes._optional_owner_id(owner_id)
        )

    async def hide(
        self, sandbox_id: str, port: int, *, owner_id: str | None = None
    ) -> None:
        """Removes the public URL of a port and closes its open connections. The
        process that listens on the port continues to run. Hiding a port that
        is not exposed succeeds.

        Raises:
            ClientError: status_code is 404 because the sandbox does not exist.
            ServerError: The API cannot confirm that the connections are
                closed. The port is hidden; retry to confirm.
        """
        await self._sandboxes.api.hide_port(
            sandbox_id, port, self._sandboxes._optional_owner_id(owner_id)
        )

    async def get(
        self, sandbox_id: str, port: int, *, owner_id: str | None = None
    ) -> ExposedPort:
        """Returns an exposed port and its public URL.

        Raises:
            PortNotExposedError: The port is not exposed.
            ClientError: status_code is 404 because the sandbox does not exist.
        """
        return await self._sandboxes.api.get_port(
            sandbox_id, port, self._sandboxes._optional_owner_id(owner_id)
        )

    async def list(
        self, sandbox_id: str, *, owner_id: str | None = None
    ) -> _ExposedPortList:
        """Lists the exposed ports of a sandbox and their public URLs. Returns an
        empty list if the sandbox exposes none.

        Raises:
            ClientError: status_code is 404 because the sandbox does not exist.
        """
        return await self._sandboxes.api.list_ports(
            sandbox_id, self._sandboxes._optional_owner_id(owner_id)
        )


class CredentialClient:
    """Credentials that Render adds to requests from a sandbox group's
    sandboxes, accessed via ``SandboxClient.credentials``.

    When a request from a sandbox matches a credential's domain, methods and
    paths, Render adds the secret value to it, so code in the sandbox never
    sees the secret. The API never returns secret values.

    Creating, deleting and restoring a credential, and changing its domain or
    value, need an admin of the workspace.
    """

    def __init__(self, sandboxes: SandboxClient):
        self._sandboxes = sandboxes

    async def create(
        self,
        *,
        sandbox_group_id: str,
        credential_id: str,
        domain: str,
        value: str,
        injection: CredentialInjection,
        methods: Sequence[str] | None = None,
        paths: Sequence[str] | None = None,
        enabled: bool | None = None,
    ) -> Credential:
        """Creates a credential in a sandbox group.

        credential_id is a URL-safe name, case sensitive and unique within the
        group. domain is the exact public hostname it applies to, like
        ``api.openai.com``. value is the secret, at most 5 KiB. injection says
        how the secret is added to a matching request. methods, like
        ``["POST"]``, and paths, like ``["/v1/**"]``, narrow which requests
        match; omit them to match any. enabled defaults to True.

        A group holds at most 25 credentials.

        Raises:
            ClientError: With status_code 409 if the group already has
                credential_id.
        """
        return await self._sandboxes.api.create_credential(
            sandbox_group_id,
            credential_id,
            domain,
            value,
            injection,
            enabled,
            methods,
            paths,
        )

    async def from_id(self, *, sandbox_group_id: str, credential_id: str) -> Credential:
        """Retrieves a credential by ID.

        Raises:
            CredentialNotFoundError: The credential or the sandbox group does
                not exist.
        """
        return await self._sandboxes.api.get_credential(sandbox_group_id, credential_id)

    async def list(self, *, sandbox_group_id: str) -> _CredentialList:
        """Lists every credential in a sandbox group, sorted by ID."""
        return await self._sandboxes.api.list_credentials(sandbox_group_id)

    async def update(
        self,
        *,
        sandbox_group_id: str,
        credential_id: str,
        domain: str | None = None,
        value: str | None = None,
        injection: CredentialInjection | None = None,
        methods: Sequence[str] | None = None,
        paths: Sequence[str] | None = None,
        enabled: bool | None = None,
    ) -> Credential:
        """Changes a credential.

        Arguments left as None keep their current value. An empty methods or
        paths list clears that filter, so the credential matches any method
        or path. Changing domain or value needs an admin. Passing value
        always creates a new version, even when the value is unchanged.

        Raises:
            CredentialNotFoundError: The credential or the sandbox group does
                not exist.
        """
        return await self._sandboxes.api.update_credential(
            sandbox_group_id,
            credential_id,
            value,
            domain,
            enabled,
            methods,
            paths,
            injection,
        )

    async def delete(self, *, sandbox_group_id: str, credential_id: str) -> None:
        """Deletes a credential and its versions.

        Deleting a credential that does not exist succeeds.
        """
        await self._sandboxes.api.delete_credential(sandbox_group_id, credential_id)

    async def list_versions(
        self, *, sandbox_group_id: str, credential_id: str
    ) -> _CredentialVersionList:
        """Lists the versions of a credential, newest first.

        The API keeps the current configuration and the three most recently
        active earlier ones, with every version that used them.

        Raises:
            CredentialNotFoundError: The credential or the sandbox group does
                not exist.
        """
        return await self._sandboxes.api.list_credential_versions(
            sandbox_group_id, credential_id
        )

    async def restore(
        self, *, sandbox_group_id: str, credential_id: str, version_id: int
    ) -> Credential:
        """Makes an earlier version's configuration and value current again.

        Creates a new version whose restored_from_version_id is version_id.

        Raises:
            CredentialNotFoundError: The credential, the sandbox group or the
                version does not exist.
        """
        return await self._sandboxes.api.restore_credential(
            sandbox_group_id, credential_id, version_id
        )
