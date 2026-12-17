"""A command running in a sandbox over an exec session WebSocket."""

from __future__ import annotations

import contextlib
import inspect
import json
from collections.abc import Callable
from types import TracebackType
from typing import Any

from websockets.asyncio.client import ClientConnection
from websockets.exceptions import ConnectionClosed

from render.sandbox import _background
from render.sandbox.errors import (
    SandboxExecError,
    SandboxExecStreamError,
)
from render.sandbox.types import SandboxProcessResult

# Binary message prefixes: the first byte names the stream.
_STDIN = b"\x00"
_STDOUT = 1
_STDERR = 2

# The server drops a connection whose message is over 1 MiB, so stdin goes out
# in pieces well under that.
_STDIN_CHUNK_SIZE = 256 * 1024

# The signals the sandbox accepts. It ignores any other name without saying so,
# so the client checks.
SIGNALS = frozenset(
    {"SIGHUP", "SIGINT", "SIGQUIT", "SIGKILL", "SIGTERM", "SIGUSR1", "SIGUSR2"}
)

# Synchronous callbacks may return values, such as a byte count from write().
OutputCallback = Callable[[bytes], object]


def _validate_output_callback(callback: OutputCallback | None, name: str) -> None:
    if callback is None:
        return
    for func in (callback, callback.__call__):
        if inspect.iscoroutinefunction(func) or inspect.isasyncgenfunction(func):
            raise TypeError(f"{name} must be a synchronous callback")


def _call_output_callback(
    callback: OutputCallback | None, data: bytes, name: str
) -> None:
    if callback is None:
        return
    result = callback(data)
    if inspect.isawaitable(result) or inspect.isasyncgen(result):
        # Close an unstarted coroutine so rejecting it doesn't emit a warning.
        if inspect.iscoroutine(result):
            result.close()
        raise TypeError(f"{name} must be a synchronous callback")


class SandboxProcess:
    """A command running in a sandbox, started with ``sandboxes.spawn``.

    Write to its stdin with send_stdin and close_stdin, signal it with kill,
    and get how it ended with wait. close, or leaving the ``async with`` block,
    kills the process if it is still running, then closes the connection.

    If the connection drops instead, the process keeps running: its later
    output is lost and its stdin closes after one minute. There is no way to
    reattach to it. To stop it, call the sandbox's stop execution endpoint
    with its id.

    The output callbacks must be synchronous. They run on the task that reads
    the connection, so a slow one holds up the rest of the output. An awaitable
    callback result raises TypeError from wait.
    """

    def __init__(
        self,
        connection: ClientConnection,
        *,
        on_stdout: OutputCallback | None = None,
        on_stderr: OutputCallback | None = None,
    ) -> None:
        self._connection = connection
        self._on_stdout = on_stdout
        self._on_stderr = on_stderr
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._id: str | None = None
        self._result: SandboxProcessResult | None = None
        self._error: BaseException | None = None
        self._reader: _background.AReader | None = None
        self._stdin_lock = _background.ALock()
        self._stdin_closed = False
        self._closing = False
        # Set once the sandbox sends the terminal message: the process has
        # ended, or never ran.
        self._ended = False

    @property
    def id(self) -> str:
        """The execution ID, like ``exe-...``.

        Empty when the command ended before it started, such as when the
        sandbox was stopping.
        """
        return self._id or ""

    async def _start(self, command: str) -> None:
        """Start command and return once it runs, or once it has ended."""
        try:
            # If the connection is already gone, _read reports it.
            with contextlib.suppress(ConnectionClosed):
                await self._connection.send(
                    json.dumps({"type": "start", "command": command})
                )
            await self._read(until_started=True)
        except BaseException:
            # Includes cancellation. The process outlives a closed connection,
            # so kill it first.
            await self._kill_and_close()
            raise
        if self._error is not None:
            raise self._error
        if self._result is not None:
            return
        self._reader = _background.astart(self._read)

    async def _read(self, until_started: bool = False) -> None:
        """Handle messages until the terminal one, or until the process starts
        when until_started is set. Records the outcome for wait."""
        try:
            while not (until_started and self._id is not None):
                if self._handle(await self._connection.recv()):
                    break
            else:
                return
        except ConnectionClosed:
            if self._result is None and self._error is None:
                if self._closing:
                    message = "the sandbox process was closed before it exited"
                else:
                    message = "the sandbox session ended without an exit message"
                self._error = SandboxExecError(message)
        except Exception as exc:
            # A bad message or a callback that raised. The process is killed,
            # and wait raises exc.
            self._error = exc
        await self._kill_and_close()

    def _handle(self, message: str | bytes) -> bool:
        """Handle one message and report whether it was the terminal one."""
        if isinstance(message, bytes):
            data = message[1:]
            if not data:
                return False
            if message[0] == _STDOUT:
                self._stdout += data
                _call_output_callback(self._on_stdout, data, "on_stdout")
            elif message[0] == _STDERR:
                self._stderr += data
                _call_output_callback(self._on_stderr, data, "on_stderr")
            return False

        payload = _load_message(message)
        kind = payload.get("type")
        if kind == "started":
            self._id = str(payload.get("execution_id") or "")
        elif kind == "exit":
            exit_code = payload.get("exit_code")
            if not isinstance(exit_code, int):
                raise SandboxExecError(
                    f"sandbox exit message has no exit code: {message}"
                )
            self._ended = True
            self._result = SandboxProcessResult(
                exit_code=exit_code,
                signal=payload.get("signal") or None,
                stdout=self._stdout.decode("utf-8", errors="replace"),
                stderr=self._stderr.decode("utf-8", errors="replace"),
            )
            return True
        elif kind == "error":
            self._ended = True
            self._error = SandboxExecStreamError(0, str(payload.get("message", "")))
            return True
        # Skip types this version doesn't know, so a newer server still works.
        return False

    async def send_stdin(self, data: str | bytes) -> None:
        """Write data to the process's stdin. A str is encoded as UTF-8.

        Returns once the data is handed to the connection, so a process that
        isn't reading stdin slows the caller down instead of growing a buffer.
        Raises SandboxExecError if stdin is closed or the session has ended.
        """
        if isinstance(data, str):
            data = data.encode("utf-8")
        view = memoryview(data)
        async with self._stdin_lock:
            if self._stdin_closed:
                raise SandboxExecError("stdin is closed")
            for offset in range(0, len(view), _STDIN_CHUNK_SIZE):
                chunk = view[offset : offset + _STDIN_CHUNK_SIZE]
                try:
                    await self._connection.send(b"".join((_STDIN, chunk)))
                except ConnectionClosed as exc:
                    raise SandboxExecError(
                        "can't write stdin: the sandbox session has ended"
                    ) from exc

    async def close_stdin(self) -> None:
        """Close the process's stdin, so it reads end of file.

        Safe to call more than once, and after the process has ended.
        """
        async with self._stdin_lock:
            if self._stdin_closed:
                return
            self._stdin_closed = True
            with contextlib.suppress(ConnectionClosed):
                await self._connection.send(json.dumps({"type": "close_stdin"}))

    async def kill(self, signal: str = "SIGKILL") -> None:
        """Send signal to the process's group, as a terminal sends Ctrl-C.

        signal is one of SIGHUP, SIGINT, SIGQUIT, SIGKILL, SIGTERM, SIGUSR1 or
        SIGUSR2; anything else raises ValueError. The signal doesn't wait
        behind a stdin write that is still in progress. Does nothing once the
        process has ended. Call wait to see how it ended.
        """
        if signal not in SIGNALS:
            raise ValueError(
                f"unsupported signal {signal!r}; use one of {', '.join(sorted(SIGNALS))}"
            )
        with contextlib.suppress(ConnectionClosed):
            await self._connection.send(
                json.dumps({"type": "signal", "signal": signal})
            )

    async def wait(self) -> SandboxProcessResult:
        """Wait for the process to end and return how it ended.

        A non-zero exit code is a result, not an exception. Raises
        SandboxExecStreamError if the sandbox reports an error instead of an
        exit, SandboxExecError if the connection ends without either, and the
        exception an output callback raised, if one did. Cancelling wait
        leaves the process running.
        """
        if self._reader is not None:
            await _background.ajoin(self._reader)
        if self._error is not None:
            raise self._error
        if self._result is None:
            raise SandboxExecError("the sandbox session ended without an exit message")
        return self._result

    async def close(self) -> None:
        """Kill the process if it is still running, then close the connection.

        Once the process has ended, this only closes the connection, and wait
        still returns its result. If the connection has already dropped, the
        process can't be reached and keeps running; see the class docstring.
        """
        self._closing = True
        await self._kill_and_close()
        if self._reader is not None:
            await _background.ajoin(self._reader)

    async def _kill_and_close(self) -> None:
        """Send SIGKILL unless the process has ended, then close the
        connection. The signal goes out ahead of the close frame. Closing
        alone would leave the process running."""
        if not self._ended:
            with contextlib.suppress(ConnectionClosed):
                await self._connection.send(
                    json.dumps({"type": "signal", "signal": "SIGKILL"})
                )
        await self._connection.close()

    async def __aenter__(self) -> SandboxProcess:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()


def _load_message(message: str) -> dict[str, Any]:
    try:
        payload = json.loads(message)
    except json.JSONDecodeError as exc:
        raise SandboxExecError(
            f"failed to parse sandbox session message: {message}"
        ) from exc
    if not isinstance(payload, dict):
        raise SandboxExecError(f"unexpected sandbox session message: {message}")
    return payload
