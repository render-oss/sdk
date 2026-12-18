"""Async flows, the threads and loops they and their steps run on, and
the one-call-at-a-time rule."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
import threading
import time

import pytest

from render.client.errors import FlowNestedStepError, StepError, TerminalFlowError
from render.workflows._models.step import StepKey
from render.workflows.app import Workflows
from render.workflows.client import Status, UDSClient
from render.workflows.durable_context import (
    DurableFlowContext,
    FlowSuspended,
    _current_step_context,
)
from render.workflows.executor import TaskExecutor
from render.workflows.task import Retry
from render.workflows.tests.flow_loop_harness import on_flow_loop, run_on_flow_loop
from render.workflows.tests.test_flow import (
    decode,
    flow_input,
    requests,
    step_seqs,
    suspend_at_wait,
    wake_every_sleep,
)


@pytest.fixture
def mock_client(mocker):
    mock = mocker.create_autospec(UDSClient, spec_set=True)
    mock.post_callback = mocker.AsyncMock()
    return mock


@pytest.fixture
def ctx(mock_client):
    with DurableFlowContext(mock_client, flow_input()) as ctx:
        yield ctx


@pytest.fixture
def sleeps(mocker):
    return mocker.patch("render.workflows.durable_context.time").sleep


async def execute(app, mock_client):
    return await TaskExecutor(app._registry, mock_client).execute(
        "wf", [], input_response=flow_input()
    )


@on_flow_loop
async def test_an_async_step_returns_its_awaited_result(ctx, mock_client):
    async def charge(order_id: str, total: int) -> dict:
        await asyncio.sleep(0)
        return {"id": f"ch-{order_id}", "total": total}

    assert await ctx.step("charge", charge, "o-1", 30) == {"id": "ch-o-1", "total": 30}

    start, complete = requests(mock_client)
    assert decode(start["input"]) == ["o-1", 30]
    assert decode(complete["outcome"]["output"]["data"]) == {
        "id": "ch-o-1",
        "total": 30,
    }

    # A function that returns a coroutine runs as an async step too.
    assert await ctx.step("lazy", lambda: charge("o-2", 5)) == {
        "id": "ch-o-2",
        "total": 5,
    }


@on_flow_loop
async def test_async_steps_share_one_loop_that_the_attempt_closes(mock_client):
    # A stand-in for a connection pool: a future works only on the loop that
    # created it.
    pending: dict[str, asyncio.Future[str]] = {}

    async def connect() -> None:
        loop = asyncio.get_running_loop()
        pending["ready"] = loop.create_future()
        loop.call_later(0.01, pending["ready"].set_result, "connected")

    async def use() -> str:
        return await pending["ready"]

    with DurableFlowContext(mock_client, flow_input()) as ctx:
        await ctx.step("connect", connect)
        await ctx.step("sync", lambda: None)
        assert await ctx.step("use", use) == "connected"

    assert pending["ready"].get_loop().is_closed()


def attempt_seconds(mock_client, step) -> float:
    """Times one attempt on a daemon thread, so a hung attempt fails the test
    instead of hanging it."""
    took: list[float] = []

    async def attempt() -> None:
        started = time.monotonic()
        with DurableFlowContext(mock_client, flow_input()) as ctx:
            await ctx.step("step", step)
        took.append(time.monotonic() - started)

    thread = threading.Thread(target=run_on_flow_loop, args=(attempt(),), daemon=True)
    thread.start()
    thread.join(10)
    assert took, "the attempt didn't end"
    return took[0]


def test_a_task_that_ignores_every_cancel_doesnt_hold_the_attempt(
    mock_client, monkeypatch, caplog
):
    monkeypatch.setattr("render.workflows._step_loop._CLEANUP_SECONDS", 0.1)

    async def stubborn() -> None:
        while True:
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.sleep(3600)

    strays = []

    async def leave_stubborn_task() -> None:
        strays.append(asyncio.get_running_loop().create_task(stubborn()))
        # Lets the task start, so it can catch its cancellation.
        await asyncio.sleep(0)

    with caplog.at_level(logging.WARNING, logger="render.workflows._step_loop"):
        assert attempt_seconds(mock_client, leave_stubborn_task) < 1

    assert "ignored their cancellation" in caplog.text


def test_a_timed_out_thread_doesnt_hold_the_attempt(mock_client, monkeypatch):
    monkeypatch.setattr("render.workflows._step_loop._CLEANUP_SECONDS", 0.1)
    # Stands in for time.sleep(8), but lets the thread go when the test ends.
    release = threading.Event()

    async def time_out() -> str:
        try:
            await asyncio.wait_for(asyncio.to_thread(release.wait, 8), 0.1)
        except TimeoutError:
            return "timed out"
        return "finished"

    try:
        assert attempt_seconds(mock_client, time_out) < 1
    finally:
        release.set()


@on_flow_loop
async def test_an_async_step_sees_its_step_context(ctx, sleeps):
    seen = []

    async def flaky() -> None:
        step = _current_step_context()
        assert step is not None
        seen.append((step.name, step.step_key.seq, step.attempt))
        if step.attempt == 0:
            raise ConnectionError("timeout")

    await ctx.step("flaky", flaky, retry=Retry(max_retries=1, wait_duration_ms=0))

    assert seen == [("flaky", 0, 0), ("flaky", 0, 1)]
    assert _current_step_context() is None


@on_flow_loop
async def test_an_async_step_retries_then_fails_like_a_sync_step(
    ctx, mock_client, sleeps
):
    calls = 0

    async def declined() -> None:
        nonlocal calls
        calls += 1
        raise ValueError("card declined")

    with pytest.raises(StepError, match="card declined"):
        await ctx.step(
            "declined", declined, retry=Retry(max_retries=2, wait_duration_ms=10)
        )

    assert calls == 3
    assert [w["kind"] for w in requests(mock_client)] == [
        "start",
        "attempt",
        "attempt",
        "complete",
    ]
    assert sleeps.call_count == 2


@on_flow_loop
async def test_a_step_that_cancels_itself_fails_and_retries(ctx, mock_client, sleeps):
    calls = 0

    async def awaits_a_cancelled_task() -> None:
        nonlocal calls
        calls += 1
        task = asyncio.ensure_future(asyncio.sleep(10))
        task.cancel()
        await task

    with pytest.raises(StepError, match="awaitable was cancelled"):
        await ctx.step(
            "self_cancel",
            awaits_a_cancelled_task,
            retry=Retry(max_retries=2, wait_duration_ms=0),
        )

    assert calls == 3
    assert [w["kind"] for w in requests(mock_client)] == [
        "start",
        "attempt",
        "attempt",
        "complete",
    ]


def test_sys_exit_in_an_async_step_reaches_the_flow(mock_client):
    async def exits() -> None:
        sys.exit(3)

    raised: list[BaseException] = []

    async def run_flow() -> None:
        try:
            with DurableFlowContext(mock_client, flow_input()) as attempt:
                await attempt.step("exits", exits)
        except BaseException as e:
            raised.append(e)

    flow = threading.Thread(target=run_on_flow_loop, args=(run_flow(),), daemon=True)
    flow.start()
    flow.join(5)

    assert not flow.is_alive()
    assert isinstance(raised[0], SystemExit)
    assert raised[0].code == 3


@on_flow_loop
async def test_a_ctx_call_inside_an_async_step_fails_the_run(mock_client):
    async def nested() -> None:
        await attempt.step("inner", lambda: None)

    with (
        pytest.raises(FlowNestedStepError, match="step 'nested'") as raised,
        DurableFlowContext(mock_client, flow_input()) as attempt,
    ):
        await attempt.step(
            "nested", nested, retry=Retry(max_retries=3, wait_duration_ms=0)
        )

    assert attempt.run_failure is raised.value
    assert [w["kind"] for w in requests(mock_client)] == ["start"]


@on_flow_loop
async def test_a_task_the_step_leaves_running_is_cancelled_and_logged(ctx, caplog):
    async def fan_out() -> list[int]:
        async def square(x: int) -> int:
            return x * x

        return list(await asyncio.gather(square(2), square(3)))

    stray_cancelled = threading.Event()

    async def stray() -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            stray_cancelled.set()
            raise

    # Held, so the garbage collector can't destroy the task before the step
    # returns.
    strays = []

    async def fire_and_forget() -> str:
        strays.append(asyncio.get_running_loop().create_task(stray(), name="stray"))
        await asyncio.sleep(0)
        return "done"

    with caplog.at_level(logging.WARNING, logger="render.workflows._step_loop"):
        assert await ctx.step("fan_out", fan_out) == [4, 9]
        assert caplog.text == ""
        assert await ctx.step("notify", fire_and_forget) == "done"

    assert stray_cancelled.is_set()
    assert "Step 'notify' returned with 1 task(s) still running" in caplog.text
    assert "'stray'" in caplog.text


@pytest.mark.asyncio
async def test_flows_and_steps_run_off_each_others_event_loops(mock_client):
    app = Workflows()
    runner_thread = threading.current_thread()
    seen = {}

    async def ping() -> str:
        return "pong"

    def sync_step() -> str:
        seen["sync"] = threading.current_thread()
        # Fails on a thread where a loop is running.
        return asyncio.run(ping())

    async def async_step() -> str:
        seen["async"] = threading.current_thread()
        seen["step_loop"] = asyncio.get_running_loop()
        return await ping()

    @app.flow
    async def wf(ctx) -> list:
        seen["flow"] = threading.current_thread()
        seen["flow_loop"] = asyncio.get_running_loop()
        return [await ctx.step("sync", sync_step), await ctx.step("async", async_step)]

    assert await execute(app, mock_client) == ["pong", "pong"]
    assert seen["flow"] is not runner_thread
    assert seen["sync"] is seen["async"]
    assert seen["sync"] is not seen["flow"]
    assert seen["step_loop"] is not seen["flow_loop"]


async def gather_two_calls(ctx) -> None:
    await asyncio.gather(ctx.step("first", lambda: 1), ctx.step("second", lambda: 2))


async def call_from_another_task_and_catch(ctx) -> None:
    async def sneaky() -> None:
        with contextlib.suppress(Exception):
            await ctx.step("second", lambda: 2)

    task = asyncio.create_task(sneaky())
    await ctx.step("first", lambda: 1)
    await task


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [gather_two_calls, call_from_another_task_and_catch])
async def test_a_ctx_call_made_while_another_is_open_fails_the_run(mock_client, body):
    app = Workflows()

    @app.flow
    async def wf(ctx) -> None:
        await body(ctx)

    with pytest.raises(
        TerminalFlowError,
        match=r"one ctx call at a time.*Step 0 \('first'\) is still open",
    ):
        await execute(app, mock_client)

    # The second call never starts. The first may not either: the attempt
    # stops at the end of the turn the run failed in.
    assert step_seqs(mock_client) <= {0}
    callback = mock_client.post_callback.await_args.args[0]
    assert callback.status == Status.ERROR


@pytest.mark.asyncio
async def test_cancelling_the_attempt_cancels_its_async_step(mock_client):
    app = Workflows()
    started = threading.Event()
    step_cancelled = threading.Event()

    async def hang() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            step_cancelled.set()
            raise

    after = []
    flow_done = threading.Event()

    @app.flow
    async def wf(ctx) -> None:
        try:
            # A flow that swallows the cancel still stops.
            with contextlib.suppress(asyncio.CancelledError):
                await ctx.step("hang", hang)
            await ctx.step("after", lambda: after.append(True))
        finally:
            flow_done.set()

    attempt = asyncio.ensure_future(execute(app, mock_client))
    assert await asyncio.to_thread(started.wait, 5)
    attempt.cancel()

    with pytest.raises(asyncio.CancelledError):
        await attempt
    assert await asyncio.to_thread(step_cancelled.wait, 5)
    assert await asyncio.to_thread(flow_done.wait, 5)
    assert after == []
    assert [w["kind"] for w in requests(mock_client)] == ["start"]
    mock_client.post_callback.assert_not_called()


@pytest.mark.asyncio
async def test_cancelling_the_attempt_during_a_sync_step_stops_the_flow(
    mock_client,
):
    app = Workflows()
    started = threading.Event()
    release = threading.Event()
    later = []
    flow_done = threading.Event()

    def slow() -> None:
        started.set()
        release.wait(5)

    async def next_step() -> None:
        later.append(True)

    @app.flow
    async def wf(ctx) -> None:
        try:
            await ctx.step("slow", slow)
            await ctx.step("next", next_step)
        finally:
            flow_done.set()

    attempt = asyncio.ensure_future(execute(app, mock_client))
    assert await asyncio.to_thread(started.wait, 5)
    attempt.cancel()
    with pytest.raises(asyncio.CancelledError):
        await attempt
    release.set()

    assert await asyncio.to_thread(flow_done.wait, 5)
    assert later == []
    assert [w["kind"] for w in requests(mock_client)] == ["start", "complete"]
    mock_client.post_callback.assert_not_called()


@pytest.mark.asyncio
async def test_a_ctx_call_while_a_sleep_waits_fails_the_run(mock_client):
    app = Workflows()
    wake_every_sleep(mock_client)

    @app.flow
    async def wf(ctx) -> None:
        await asyncio.gather(ctx.sleep("1h"), ctx.step("second", lambda: 2))

    with pytest.raises(TerminalFlowError, match=r"Step 0 \('sleep'\) is still open"):
        await execute(app, mock_client)

    assert requests(mock_client) == []


@pytest.mark.asyncio
async def test_a_sleep_in_a_task_group_suspends_the_run(mock_client):
    app = Workflows()
    suspend_at_wait(mock_client)

    @app.flow
    async def wf(ctx) -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(ctx.sleep("1h"))

    with pytest.raises(FlowSuspended):
        await execute(app, mock_client)

    mock_client.post_callback.assert_not_called()


@pytest.mark.asyncio
async def test_a_woken_sleep_frees_the_slot_for_the_next_call(mock_client):
    app = Workflows()
    wake_every_sleep(mock_client)

    @app.flow
    async def wf(ctx) -> str:
        await ctx.sleep("1h")
        return await ctx.step("after", lambda: "ok")

    assert await execute(app, mock_client) == "ok"
    sleep_seq = mock_client.step_sleep.call_args.args[0].step_key
    assert sleep_seq == StepKey(seq=0)
    assert step_seqs(mock_client) == {1}
