"""Tests for spawn, against a local fake of the sandbox's exec session server."""

import asyncio
import inspect
import json
import socket
import threading
from collections.abc import Iterator
from functools import partial
from http import HTTPStatus
from io import BytesIO
from typing import Any

import httpx2
import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import Server, ServerConnection, serve

from render.public_api.client import AuthenticatedClient
from render.sandbox.client import SandboxClient
from render.sandbox.client_sync import SyncSandboxClient
from render.sandbox.errors import (
    SandboxExecError,
    SandboxExecStreamError,
    SandboxNotFoundError,
    SandboxSessionUnsupportedError,
)
from render.sandbox.process import SandboxProcess
from render.sandbox.types import SandboxProcessResult

SUBPROTOCOL = "render.sandbox-exec.v1"


class FakeSessionServer:
    """Speaks the server side of the exec session protocol.

    The start command picks the behavior:

    - ``cat`` echoes stdin to stdout, ``cat >&2`` to stderr. Both exit 0 on
      close_stdin, or -1 with the signal's name on a signal.
    - ``hold`` starts and then only reads until the client leaves.
    - ``unstarted`` only reads until the client leaves, never starting.
    - ``fail`` starts and then sends an error message.
    - ``drop`` starts and then drops the connection without a close frame.
    - ``stopped`` sends exit -1 without starting, like a stop before the start.
    - ``rejected`` sends an error without starting, like a bad start message.
    - ``chatty`` starts, sends an unknown text type, then exits 3.
    """

    def __init__(self) -> None:
        self.status: int | None = None
        self.status_body = ""
        self.requests: list[dict[str, Any]] = []
        self.received: list[str | bytes] = []
        self.client_left = threading.Event()
        self._server: Server | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._server = serve(
            self._handle,
            "127.0.0.1",
            0,
            subprotocols=[SUBPROTOCOL],  # type: ignore[list-item]
            process_request=self._process_request,
        )
        self._thread = threading.Thread(target=self._server.serve_forever)
        self._thread.start()

    def stop(self) -> None:
        assert self._server is not None
        assert self._thread is not None
        self._server.shutdown()
        self._thread.join()

    @property
    def uri(self) -> str:
        assert self._server is not None
        host, port = self._server.socket.getsockname()[:2]
        return f"http://{host}:{port}/runs/session"

    def _process_request(self, connection: ServerConnection, request: Any) -> Any:
        self.requests.append(
            {
                "path": request.path,
                "authorization": request.headers.get("Authorization"),
                "protocol": request.headers.get("Sec-WebSocket-Protocol"),
            }
        )
        if self.status is not None:
            return connection.respond(HTTPStatus(self.status), self.status_body)
        return None

    def _recv(self, connection: ServerConnection) -> str | bytes:
        message = connection.recv()
        self.received.append(message)
        return message

    def _send_json(self, connection: ServerConnection, **message: Any) -> None:
        connection.send(json.dumps(message))

    def _handle(self, connection: ServerConnection) -> None:
        try:
            start = json.loads(self._recv(connection))
            assert start["type"] == "start"
            self._run(connection, start["command"])
        except ConnectionClosed:
            pass
        finally:
            self.client_left.set()

    def _run(self, connection: ServerConnection, command: str) -> None:
        if command == "unstarted":
            while True:
                self._recv(connection)
        if command == "stopped":
            self._send_json(connection, type="exit", exit_code=-1)
            connection.close()
            return
        if command == "rejected":
            self._send_json(connection, type="error", message="command is required")
            connection.close()
            return
        self._send_json(connection, type="started", execution_id="exe-test")
        if command == "fail":
            self._send_json(connection, type="error", message="couldn't create stdin")
            connection.close()
            return
        if command == "drop":
            connection.socket.shutdown(socket.SHUT_RDWR)
            connection.socket.close()
            return
        if command == "chatty":
            self._send_json(connection, type="progress", percent=50)
            self._send_json(connection, type="exit", exit_code=3)
            connection.close()
            return
        prefix = b"\x02" if command == "cat >&2" else b"\x01"
        while True:
            message = self._recv(connection)
            if isinstance(message, bytes):
                assert message[0] == 0
                if command != "hold":
                    connection.send(prefix + message[1:])
                continue
            control = json.loads(message)
            if control["type"] == "close_stdin" and command != "hold":
                self._send_json(connection, type="exit", exit_code=0)
                connection.close()
                return
            if control["type"] == "signal" and command != "hold":
                self._send_json(
                    connection, type="exit", exit_code=-1, signal=control["signal"]
                )
                connection.close()
                return

    def stdin_messages(self) -> list[bytes]:
        return [m for m in self.received if isinstance(m, bytes)]

    def control_messages(self) -> list[dict[str, Any]]:
        return [json.loads(m) for m in self.received if isinstance(m, str)]


@pytest.fixture
def server() -> Iterator[FakeSessionServer]:
    fake = FakeSessionServer()
    fake.start()
    yield fake
    fake.stop()


def _mint_handler(server: FakeSessionServer, minted: list[dict[str, Any]]):
    def handler(request: httpx2.Request) -> httpx2.Response:
        minted.append(
            {
                "path": request.url.path,
                "query": dict(request.url.params),
                "body": request.content,
            }
        )
        return httpx2.Response(
            201,
            json={
                "executionId": "exe-test",
                "token": "session-token",
                "uri": server.uri,
                "method": "GET",
                "expiresAt": "2026-07-21T00:05:00Z",
            },
        )

    return handler


def _internal(handler) -> AuthenticatedClient:
    return AuthenticatedClient(
        base_url="https://api.test/v1",
        token="test-token",
        httpx_args={"transport": httpx2.MockTransport(handler)},
    )


@pytest.fixture
def minted() -> list[dict[str, Any]]:
    return []


@pytest.fixture
def client(server: FakeSessionServer, minted: list[dict[str, Any]]) -> SandboxClient:
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return _mint_handler(server, minted)(request)

    return SandboxClient(_internal(handler), default_owner_id="tea-test")


@pytest.fixture
def sync_client(
    server: FakeSessionServer, minted: list[dict[str, Any]]
) -> SyncSandboxClient:
    return SyncSandboxClient(
        _internal(_mint_handler(server, minted)), default_owner_id="tea-test"
    )


@pytest.fixture(params=["function", "partial", "callable", "async_generator"])
def async_output_callback(request):
    async def callback(chunk: bytes) -> None:
        raise AssertionError("async callback must not run")

    class Callback:
        async def __call__(self, chunk: bytes) -> None:
            await callback(chunk)

    async def generator(chunk: bytes):
        yield chunk

    return {
        "function": callback,
        "partial": partial(callback),
        "callable": Callback(),
        "async_generator": generator,
    }[request.param]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["on_stdout", "on_stderr"])
async def test_async_callback_is_rejected_before_connecting(
    client, server, minted, async_output_callback, name
):
    with pytest.raises(TypeError, match=f"{name} must be a synchronous callback"):
        await client.spawn("sbx-123", "cat", **{name: async_output_callback})

    assert minted == []
    assert server.requests == []


@pytest.mark.parametrize("name", ["on_stdout", "on_stderr"])
def test_sync_async_callback_is_rejected_before_connecting(
    sync_client, server, minted, async_output_callback, name
):
    with pytest.raises(TypeError, match=f"{name} must be a synchronous callback"):
        sync_client.spawn("sbx-123", "cat", **{name: async_output_callback})

    assert minted == []
    assert server.requests == []


@pytest.mark.asyncio
async def test_spawn_mints_a_session_token_and_connects_with_it(client, server, minted):
    async with await client.spawn("sbx-123", "cat") as proc:
        assert proc.id == "exe-test"
        await proc.close_stdin()
        await proc.wait()

    assert minted == [
        {
            "path": "/v1/sandboxes/sbx-123/runs/session/token",
            "query": {"ownerId": "tea-test"},
            "body": b"",
        }
    ]
    assert server.requests == [
        {
            "path": "/runs/session",
            "authorization": "Bearer session-token",
            "protocol": SUBPROTOCOL,
        }
    ]
    assert server.control_messages()[0] == {"type": "start", "command": "cat"}


@pytest.mark.asyncio
async def test_stdin_round_trip_captures_stdout(client, server):
    proc = await client.spawn("sbx-123", "cat")
    await proc.send_stdin("hello\n")
    await proc.send_stdin(b"world\n")
    await proc.close_stdin()

    result = await proc.wait()

    assert result == SandboxProcessResult(
        exit_code=0, signal=None, stdout="hello\nworld\n", stderr=""
    )
    assert server.control_messages()[-1] == {"type": "close_stdin"}


@pytest.mark.asyncio
async def test_every_byte_value_survives_both_directions(client):
    data = bytes(range(256)) * 4
    output = BytesIO()

    proc = await client.spawn("sbx-123", "cat", on_stdout=output.write)
    await proc.send_stdin(data)
    await proc.close_stdin()
    result = await proc.wait()

    assert output.getvalue() == data
    # The captured text is decoded with replacement, so it isn't byte-exact.
    assert result.stdout == data.decode("utf-8", errors="replace")


@pytest.mark.asyncio
async def test_large_stdin_goes_out_in_chunks_under_the_server_limit(client, server):
    data = bytes(range(256)) * (5 * 1024 + 7)  # a little over 1.25 MiB
    chunks: list[bytes] = []

    proc = await client.spawn("sbx-123", "cat", on_stdout=chunks.append)
    await proc.send_stdin(data)
    await proc.close_stdin()
    await proc.wait()

    messages = server.stdin_messages()
    assert len(messages) > 1
    assert all(len(m) <= 256 * 1024 + 1 for m in messages)
    assert all(m[0] == 0 for m in messages)
    assert b"".join(m[1:] for m in messages) == data
    assert b"".join(chunks) == data


@pytest.mark.asyncio
async def test_empty_stdin_sends_no_data_message(client, server):
    proc = await client.spawn("sbx-123", "cat")
    await proc.send_stdin(b"")
    await proc.close_stdin()
    await proc.wait()

    assert server.stdin_messages() == []


@pytest.mark.asyncio
async def test_stdout_and_stderr_reach_their_own_callbacks(client):
    stdout: list[bytes] = []
    stderr: list[bytes] = []

    proc = await client.spawn(
        "sbx-123",
        "cat >&2",
        on_stdout=stdout.append,
        on_stderr=stderr.append,
    )
    await proc.send_stdin(b"to stderr")
    await proc.close_stdin()
    result = await proc.wait()

    assert stdout == []
    assert stderr == [b"to stderr"]
    assert result.stdout == ""
    assert result.stderr == "to stderr"


@pytest.mark.asyncio
async def test_kill_sends_the_named_signal(client, server):
    proc = await client.spawn("sbx-123", "cat")
    await proc.kill("SIGINT")

    result = await proc.wait()

    assert server.control_messages()[-1] == {"type": "signal", "signal": "SIGINT"}
    assert result.exit_code == -1
    assert result.signal == "SIGINT"


@pytest.mark.asyncio
async def test_kill_defaults_to_sigkill(client, server):
    proc = await client.spawn("sbx-123", "cat")
    await proc.kill()
    await proc.wait()

    assert server.control_messages()[-1] == {"type": "signal", "signal": "SIGKILL"}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["SIGSTOP", "sigint", "INT", ""])
async def test_kill_rejects_an_unsupported_signal_without_sending_it(
    client, server, name
):
    async with await client.spawn("sbx-123", "cat") as proc:
        with pytest.raises(ValueError, match="unsupported signal"):
            await proc.kill(name)
        await proc.close_stdin()
        await proc.wait()

    assert all(m["type"] != "signal" for m in server.control_messages())


@pytest.mark.asyncio
async def test_close_stdin_is_idempotent_and_stdin_after_it_raises(client, server):
    proc = await client.spawn("sbx-123", "hold")
    await proc.close_stdin()
    await proc.close_stdin()
    with pytest.raises(SandboxExecError, match="stdin is closed"):
        await proc.send_stdin("late")
    await proc.close()

    closes = [m for m in server.control_messages() if m["type"] == "close_stdin"]
    assert len(closes) == 1


@pytest.mark.asyncio
async def test_501_raises_the_unsupported_error(client, server):
    server.status = 501
    server.status_body = "exec sessions aren't supported"

    with pytest.raises(SandboxSessionUnsupportedError, match="create a new sandbox"):
        await client.spawn("sbx-123", "cat")


@pytest.mark.asyncio
async def test_409_raises_an_exec_error_with_the_body(client, server):
    server.status = 409
    server.status_body = "execution exe-test was already used"

    with pytest.raises(SandboxExecError) as excinfo:
        await client.spawn("sbx-123", "cat")

    assert not isinstance(excinfo.value, SandboxSessionUnsupportedError)
    assert "409" in str(excinfo.value)
    assert "already used" in str(excinfo.value)


@pytest.mark.asyncio
async def test_404_on_the_upgrade_raises_not_found(client, server):
    server.status = 404

    with pytest.raises(SandboxNotFoundError):
        await client.spawn("sbx-123", "cat")


@pytest.mark.asyncio
async def test_error_message_makes_wait_raise(client):
    proc = await client.spawn("sbx-123", "fail")

    with pytest.raises(SandboxExecStreamError, match="couldn't create stdin"):
        await proc.wait()


@pytest.mark.asyncio
async def test_dropped_connection_makes_wait_raise(client):
    proc = await client.spawn("sbx-123", "drop")

    with pytest.raises(SandboxExecError, match="without an exit message"):
        await proc.wait()


@pytest.mark.asyncio
async def test_exit_before_started_returns_an_empty_id(client):
    proc = await client.spawn("sbx-123", "stopped")

    assert proc.id == ""
    result = await proc.wait()
    assert result.exit_code == -1
    assert result.signal is None


@pytest.mark.asyncio
async def test_error_before_started_raises_from_spawn(client):
    with pytest.raises(SandboxExecStreamError, match="command is required"):
        await client.spawn("sbx-123", "rejected")


@pytest.mark.asyncio
async def test_unknown_text_messages_are_skipped(client):
    proc = await client.spawn("sbx-123", "chatty")

    result = await proc.wait()

    assert result.exit_code == 3


SIGKILL = {"type": "signal", "signal": "SIGKILL"}


@pytest.mark.asyncio
async def test_leaving_the_context_kills_the_process_then_closes(client, server):
    async with await client.spawn("sbx-123", "hold") as proc:
        assert not server.client_left.is_set()

    assert server.client_left.wait(5)
    # The sandbox keeps a process running after its connection closes, so the
    # kill has to arrive first.
    assert server.control_messages()[-1] == SIGKILL
    with pytest.raises(SandboxExecError, match="closed before it exited"):
        await proc.wait()


@pytest.mark.asyncio
async def test_close_after_the_process_exited_sends_no_signal(client, server):
    proc = await client.spawn("sbx-123", "cat")
    await proc.close_stdin()
    assert (await proc.wait()).exit_code == 0

    await proc.close()

    assert server.client_left.wait(5)
    assert SIGKILL not in server.control_messages()


@pytest.mark.asyncio
async def test_cancelling_spawn_kills_the_process_then_closes(client, server):
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(client.spawn("sbx-123", "unstarted"), timeout=0.2)

    assert server.client_left.wait(5)
    assert server.control_messages()[-1] == SIGKILL


@pytest.mark.asyncio
async def test_cancelling_wait_leaves_the_process_running(client, server):
    proc = await client.spawn("sbx-123", "hold")

    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(proc.wait(), timeout=0.1)

    assert not server.client_left.is_set()
    await proc.close()
    assert server.client_left.wait(5)


@pytest.mark.asyncio
async def test_a_raising_callback_kills_the_process_and_surfaces_from_wait(
    client, server
):
    def boom(chunk: bytes) -> None:
        raise RuntimeError("callback failed")

    proc = await client.spawn("sbx-123", "cat", on_stdout=boom)
    await proc.send_stdin("x")

    with pytest.raises(RuntimeError, match="callback failed"):
        await proc.wait()
    assert server.client_left.wait(5)
    assert server.control_messages()[-1] == SIGKILL


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["on_stdout", "on_stderr"])
async def test_awaitable_callback_result_kills_the_process(client, server, name):
    coroutines = []

    async def callback(chunk: bytes) -> None:
        raise AssertionError("async callback must not run")

    def wrapped(chunk: bytes):
        result = callback(chunk)
        coroutines.append(result)
        return result

    command = "cat" if name == "on_stdout" else "cat >&2"
    proc = await client.spawn("sbx-123", command, **{name: wrapped})
    await proc.send_stdin("x")

    with pytest.raises(TypeError, match=f"{name} must be a synchronous callback"):
        await proc.wait()
    assert server.client_left.wait(5)
    assert server.control_messages()[-1] == SIGKILL
    assert len(coroutines) == 1
    assert inspect.getcoroutinestate(coroutines[0]) == inspect.CORO_CLOSED


@pytest.mark.parametrize("name", ["on_stdout", "on_stderr"])
def test_sync_awaitable_callback_result_kills_the_process(sync_client, server, name):
    coroutines = []

    async def callback(chunk: bytes) -> None:
        raise AssertionError("async callback must not run")

    def wrapped(chunk: bytes):
        result = callback(chunk)
        coroutines.append(result)
        return result

    command = "cat" if name == "on_stdout" else "cat >&2"
    proc = sync_client.spawn("sbx-123", command, **{name: wrapped})
    proc.send_stdin("x")

    with pytest.raises(TypeError, match=f"{name} must be a synchronous callback"):
        proc.wait()
    assert server.client_left.wait(5)
    assert server.control_messages()[-1] == SIGKILL
    assert len(coroutines) == 1
    assert inspect.getcoroutinestate(coroutines[0]) == inspect.CORO_CLOSED


def test_sync_stdin_round_trip_runs_callbacks_on_a_reader_thread(sync_client):
    threads: list[threading.Thread] = []

    def on_stdout(chunk: bytes) -> None:
        threads.append(threading.current_thread())

    with sync_client.spawn("sbx-123", "cat", on_stdout=on_stdout) as proc:
        assert proc.id == "exe-test"
        proc.send_stdin("hello\n")
        proc.close_stdin()
        result = proc.wait()

    assert result == SandboxProcessResult(
        exit_code=0, signal=None, stdout="hello\n", stderr=""
    )
    assert threads
    assert all(t is not threading.main_thread() for t in threads)


def test_sync_large_stdin_is_chunked(sync_client, server):
    data = bytes(range(256)) * (5 * 1024)

    proc = sync_client.spawn("sbx-123", "cat")
    proc.send_stdin(data)
    proc.close_stdin()
    result = proc.wait()

    assert result.exit_code == 0
    messages = server.stdin_messages()
    assert len(messages) == 5
    assert all(len(m) <= 256 * 1024 + 1 for m in messages)
    assert b"".join(m[1:] for m in messages) == data


def test_sync_kill_and_unsupported_signal(sync_client, server):
    proc = sync_client.spawn("sbx-123", "cat")
    with pytest.raises(ValueError):
        proc.kill("SIGWINCH")
    proc.kill("SIGTERM")

    result = proc.wait()

    assert result.signal == "SIGTERM"
    assert server.control_messages()[-1] == {"type": "signal", "signal": "SIGTERM"}


def test_sync_501_raises_the_unsupported_error(sync_client, server):
    server.status = 501

    with pytest.raises(SandboxSessionUnsupportedError):
        sync_client.spawn("sbx-123", "cat")


def test_sync_error_and_drop_make_wait_raise(sync_client):
    with pytest.raises(SandboxExecStreamError):
        sync_client.spawn("sbx-123", "fail").wait()
    with pytest.raises(SandboxExecError, match="without an exit message"):
        sync_client.spawn("sbx-123", "drop").wait()


def test_sync_close_kills_the_process(sync_client, server):
    proc = sync_client.spawn("sbx-123", "hold")
    proc.close()

    assert server.client_left.wait(5)
    assert server.control_messages()[-1] == SIGKILL
    with pytest.raises(SandboxExecError, match="closed before it exited"):
        proc.wait()


def test_spawn_is_exported_with_its_types():
    import render.sandbox as experimental
    import render.sandbox as sandbox

    assert sandbox.SandboxProcess is SandboxProcess
    assert experimental.SandboxProcess is SandboxProcess
    assert sandbox.SandboxProcessResult is SandboxProcessResult
    assert sandbox.SandboxSessionUnsupportedError is SandboxSessionUnsupportedError
    assert issubclass(SandboxSessionUnsupportedError, SandboxExecError)
    assert sandbox.SyncSandboxProcess.__name__ == "SyncSandboxProcess"
