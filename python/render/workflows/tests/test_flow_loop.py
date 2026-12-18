from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
import threading
from datetime import datetime, timedelta, timezone

import pytest

from render.client.errors import DeterminismError, TerminalFlowError
from render.workflows._flow_loop import _FlowLoop
from render.workflows._models.step import StepError as WireStepError
from render.workflows._models.step import StepKey
from render.workflows._models.wait import FinishedStep, WaitResult
from render.workflows._utils import serializers
from render.workflows.durable_context import DurableFlowContext, FlowSuspended
from render.workflows.tests.flow_loop_harness import flow_client, run_flow, waits
from render.workflows.tests.test_flow import (
    flow_input,
    recorded_sleep,
    recorded_step,
    replay_ctx,
    requests,
)
from render.workflows.tests.test_flow_invoke import charge, recorded_invoke

T0 = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)

NOT_A_CTX_CALL = "waiting on something other than a ctx call"


@pytest.fixture
def client(mocker):
    return flow_client(mocker)


async def _open_connection() -> None:
    await asyncio.open_connection("localhost", 80)


async def _socket_connect() -> None:
    sock = socket.socket()
    sock.setblocking(False)
    try:
        await asyncio.get_running_loop().sock_connect(sock, ("127.0.0.1", 9))
    finally:
        sock.close()


async def _threadsafe_callback() -> None:
    asyncio.get_running_loop().call_soon_threadsafe(lambda: None)


async def _timeout() -> None:
    async with asyncio.timeout(1):
        await asyncio.sleep(0)


async def _wait_for() -> None:
    await asyncio.wait_for(asyncio.get_running_loop().create_future(), timeout=1)


@pytest.mark.parametrize(
    "rejected, names",
    [
        (lambda: asyncio.sleep(1), "ctx.sleep"),
        (_timeout, "ctx.sleep"),
        (_wait_for, "ctx.sleep"),
        (lambda: asyncio.to_thread(print), "ctx.step"),
        (
            lambda: asyncio.get_running_loop().run_in_executor(None, print),
            "ctx.step",
        ),
        (_threadsafe_callback, "ctx.step"),
        (_open_connection, "ctx.step"),
        (_socket_connect, "ctx.step"),
    ],
    ids=[
        "sleep",
        "timeout",
        "wait_for",
        "to_thread",
        "run_in_executor",
        "call_soon_threadsafe",
        "open_connection",
        "sock_connect",
    ],
)
def test_a_non_durable_await_fails_the_run_even_if_caught(client, rejected, names):
    ctx = DurableFlowContext(client, flow_input())
    after = []

    async def flow():
        with contextlib.suppress(Exception):
            await rejected()
        # A ctx call after the caught error fails again.
        after.append("reached")
        await ctx.step("next", lambda: None)

    with pytest.raises(TerminalFlowError, match=names) as raised:
        run_flow(ctx, flow)

    assert ctx.run_failure is raised.value
    assert after == ["reached"]
    assert requests(client) == []


def test_asyncio_sleep_0_yields_to_the_flows_other_tasks(client):
    ctx = DurableFlowContext(client, flow_input())
    order = []

    async def other():
        order.append("other")

    async def flow():
        task = asyncio.create_task(other())
        await asyncio.sleep(0)
        order.append("flow")
        await task
        return await ctx.step("charge", lambda: "ok")

    assert run_flow(ctx, flow) == "ok"
    assert order == ["other", "flow"]


@pytest.mark.parametrize(
    "call",
    [
        lambda ctx: ctx.step("charge", lambda: "ok"),
        lambda ctx: ctx.sleep(timedelta(days=1)),
        lambda ctx: ctx.invoke(charge, "order-1"),
    ],
    ids=["step", "sleep", "invoke"],
)
def test_a_ctx_call_off_the_flow_loop_fails_instead_of_hanging(client, call):
    ctx = DurableFlowContext(client, flow_input())

    async def flow():
        return await call(ctx)

    with pytest.raises(TerminalFlowError, match="only on the flow loop"):
        asyncio.run(flow())
    assert isinstance(ctx.run_failure, TerminalFlowError)
    client.step_start.assert_not_called()
    client.step_sleep.assert_not_called()
    client.run_flow_subtask.assert_not_called()


def test_a_ctx_call_outside_any_event_loop_fails(client):
    ctx = DurableFlowContext(client, flow_input())

    with pytest.raises(TerminalFlowError, match="running on no event loop"):
        ctx.invoke(charge, "order-1")


@pytest.mark.skipif(
    not hasattr(asyncio, "eager_task_factory"), reason="Python 3.12+ only"
)
def test_a_flow_can_use_the_eager_task_factory(client):
    ctx = DurableFlowContext(client, flow_input())

    async def child():
        return await ctx.step("charge", lambda: "ok")

    async def flow():
        asyncio.get_running_loop().set_task_factory(asyncio.eager_task_factory)
        return await asyncio.create_task(child())

    assert run_flow(ctx, flow) == "ok"


def test_an_unresolvable_await_fails_at_the_block_point(client):
    ctx = DurableFlowContext(client, flow_input())
    unwound = []

    async def flow():
        await ctx.step("charge", lambda: "ok")
        try:
            await asyncio.Event().wait()
        finally:
            unwound.append("finally")

    with pytest.raises(TerminalFlowError, match=NOT_A_CTX_CALL):
        run_flow(ctx, flow)

    # The flow unwinds at teardown, and nothing waits on renderd.
    assert unwound == ["finally"]
    client.wait.assert_not_called()


def test_an_abandoned_async_generator_closes_on_the_flow_loop(client):
    ctx = DurableFlowContext(client, flow_input())
    closed = []

    async def numbers():
        try:
            yield 1
            yield 2
        finally:
            closed.append(type(asyncio.get_running_loop()))

    async def flow():
        async for n in numbers():
            return n

    assert run_flow(ctx, flow) == 1
    assert closed == [_FlowLoop]


def test_a_batch_naming_an_uncalled_step_is_a_determinism_error(client):
    ctx = replay_ctx(
        client,
        [
            recorded_sleep(0, 60_000, batch=1),
            recorded_sleep(1, 60_000, batch=1),
        ],
    )

    async def flow():
        await ctx.sleep("1m")

    with pytest.raises(DeterminismError, match="before step 1 was called"):
        run_flow(ctx, flow)


def test_a_batch_from_two_workflow_attempts_is_a_determinism_error(client):
    second_attempt = recorded_invoke(1, ["b"], done_at=T0, output=["paid b"], batch=1)
    second_attempt["workflow_attempt"] = 1
    ctx = replay_ctx(
        client,
        [
            recorded_invoke(0, ["a"], done_at=T0, output=["paid a"], batch=1),
            second_attempt,
        ],
    )

    async def flow():
        # The one-call guard stops a flow holding two steps at once, so this
        # starts them through the internals, releasing the slot after each.
        futures = []
        for arg in ["a", "b"]:
            futures.append(ctx._start_invoke("charge", serializers.encode([arg])))
            ctx._open_step = None
        await ctx._wait_for(futures[0])

    with pytest.raises(DeterminismError, match="workflow attempts 0, 1"):
        run_flow(ctx, flow)


def test_a_replay_that_never_reaches_a_recorded_batch_fails_at_completion(client):
    ctx = replay_ctx(
        client, [recorded_invoke(0, ["a"], done_at=T0, output=["paid a"], batch=1)]
    )

    async def flow():
        # Called, but never awaited, so batch 1 is never served.
        ctx.invoke(charge, "a").close()  # type: ignore[attr-defined]
        ctx._open_step = None

    with pytest.raises(DeterminismError, match="flow completion before that wait"):
        run_flow(ctx, flow)


def test_a_1_14_history_resumes_from_its_suspended_sleep(client):
    # 1.14.0 stamped nothing: the step and the sleep have no batch, and the
    # sleep is still open.
    ctx = replay_ctx(
        client,
        [
            recorded_step(0, "charge", [], output="paid"),
            recorded_sleep(1, 60_000, done=False),
        ],
    )

    async def flow():
        paid = await ctx.step("charge", lambda: "ran again")
        await ctx.sleep("1m")
        return paid, await ctx.step("receipt", lambda: "sent")

    assert run_flow(ctx, flow) == ("paid", "sent")
    assert waits(client) == [([1], 1)]
    # The open sleep is posted again; only the new step starts.
    assert client.step_sleep.call_count == 1
    assert [
        (r["kind"], r.get("step_key", r.get("key"))["seq"]) for r in requests(client)
    ] == [
        ("start", 2),
        ("complete", 2),
    ]


def test_a_1_14_history_replays_its_unstamped_steps_at_their_call(client):
    ctx = replay_ctx(
        client,
        [
            recorded_step(0, "charge", [], output="paid"),
            recorded_invoke(1, ["a"], done_at=T0, output=["paid a"]),
            recorded_sleep(2, 60_000),
        ],
    )

    async def flow():
        await ctx.step("charge", lambda: "ran again")
        await ctx.invoke(charge, "a")
        await ctx.sleep("1m")
        return "done"

    assert run_flow(ctx, flow) == "done"
    client.wait.assert_not_called()
    assert requests(client) == []


def test_suspend_tears_down_with_no_surviving_tasks(client, caplog):
    client.wait.side_effect = None
    client.wait.return_value = WaitResult(action="suspending")
    ctx = DurableFlowContext(client, flow_input())
    seen = []

    async def background():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            seen.append("background cancelled")
            raise

    async def flow():
        task = asyncio.create_task(background())
        try:
            await ctx.sleep("1m")
        except asyncio.CancelledError:
            seen.append("flow cancelled")
            # A ctx call during teardown raises instead of starting a step.
            with pytest.raises(asyncio.CancelledError):
                await ctx.step("cleanup", lambda: None)
            raise
        await task

    with (
        caplog.at_level(logging.WARNING),
        pytest.raises(FlowSuspended),
    ):
        run_flow(ctx, flow)

    assert sorted(seen) == ["background cancelled", "flow cancelled"]
    assert "still waiting" not in caplog.text
    assert waits(client) == [([0], 1)]


def test_a_task_that_ignores_teardown_is_logged(client, caplog):
    ctx = DurableFlowContext(client, flow_input())
    left = []

    async def stubborn():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await asyncio.Event().wait()

    async def flow():
        left.append(asyncio.create_task(stubborn(), name="stubborn"))
        await asyncio.sleep(0)
        return "done"

    with caplog.at_level(logging.WARNING):
        assert run_flow(ctx, flow) == "done"

    assert "were still waiting when the flow attempt ended: ['stubborn']" in (
        caplog.text
    )


@pytest.mark.timeout(10)
def test_a_task_that_keeps_yielding_through_teardown_is_logged(client, caplog):
    ctx = DurableFlowContext(client, flow_input())

    async def stubborn():
        while True:
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.sleep(0)

    async def flow():
        asyncio.create_task(stubborn(), name="stubborn")
        return "done"

    with caplog.at_level(logging.WARNING):
        assert run_flow(ctx, flow) == "done"

    assert "were still waiting when the flow attempt ended: ['stubborn']" in (
        caplog.text
    )


def test_cancel_during_wait_stops_the_attempt_when_wait_returns(client):
    ctx = DurableFlowContext(client, flow_input())

    def cancel_then_finish(targets, batch):
        # renderd holds /wait open; a cancel arrives meanwhile.
        ctx._cancel_steps()
        return WaitResult(
            action="proceed",
            finished=tuple(FinishedStep(step_key=key) for key in targets),
        )

    client.wait.side_effect = cancel_then_finish
    after = []

    async def flow():
        await ctx.sleep("1m")
        after.append("resumed")
        await ctx.step("next", lambda: None)

    with pytest.raises(asyncio.CancelledError):
        run_flow(ctx, flow)

    assert after == []
    assert waits(client) == [([0], 1)]
    assert requests(client) == []


def test_cancel_wakes_a_driver_waiting_for_a_step(client):
    ctx = DurableFlowContext(client, flow_input())
    started = threading.Event()
    release = threading.Event()

    def slow():
        started.set()
        release.wait(5)
        return "late"

    def cancel():
        started.wait(5)
        ctx._cancel_steps()

    canceller = threading.Thread(target=cancel)
    canceller.start()

    async def flow():
        return await ctx.step("slow", slow)

    try:
        with pytest.raises(asyncio.CancelledError):
            run_flow(ctx, flow)
    finally:
        release.set()
        canceller.join()


def test_wait_runs_on_the_flow_thread(client):
    ctx = DurableFlowContext(client, flow_input())
    threads = []

    def wait(targets, batch):
        threads.append(threading.current_thread())
        return WaitResult(
            action="proceed",
            finished=tuple(FinishedStep(step_key=key) for key in targets),
        )

    client.wait.side_effect = wait

    async def flow():
        await ctx.sleep("1m")
        return threading.current_thread()

    assert run_flow(ctx, flow) is threads[0]


def test_a_wait_that_finishes_another_step_settles_only_its_targets(client):
    client.wait.side_effect = None
    client.wait.return_value = WaitResult(
        action="proceed",
        finished=(
            FinishedStep(step_key=StepKey(seq=0)),
            FinishedStep(step_key=StepKey(seq=7)),
        ),
    )
    ctx = DurableFlowContext(client, flow_input())

    async def flow():
        await ctx.sleep("1m")
        return "woke"

    assert run_flow(ctx, flow) == "woke"


def test_a_step_a_wait_names_twice_keeps_its_first_outcome(client):
    # Step history keeps a step's first outcome. A /wait answer that names
    # the step again, in the same answer or a later one, settles nothing.
    declined = WireStepError(name="TaskError", message="card declined")
    answers = iter(
        [
            WaitResult(
                action="proceed",
                finished=(
                    FinishedStep(step_key=StepKey(seq=0), output='["paid"]'),
                    FinishedStep(step_key=StepKey(seq=0), error=declined),
                ),
            ),
            WaitResult(
                action="proceed",
                finished=(
                    FinishedStep(step_key=StepKey(seq=0), error=declined),
                    FinishedStep(step_key=StepKey(seq=1), output='["shipped"]'),
                ),
            ),
        ]
    )
    client.wait.side_effect = lambda targets, batch: next(answers)
    ctx = DurableFlowContext(client, flow_input())

    async def flow():
        paid = await ctx.invoke(charge, "order-1")
        shipped = await ctx.invoke(charge, "order-2")
        return paid, shipped

    assert run_flow(ctx, flow) == ("paid", "shipped")
    assert waits(client) == [([0], 1), ([1], 2)]


async def _poll(task: asyncio.Task) -> object:
    """Wait for a task by yielding until it's done, instead of awaiting it."""
    while not task.done():
        await asyncio.sleep(0)
    return task.result()


@pytest.mark.timeout(10)
def test_a_flow_polling_a_step_with_sleep_0_gets_its_result(client):
    ctx = DurableFlowContext(client, flow_input())

    async def flow():
        return await _poll(asyncio.create_task(ctx.step("charge", lambda: "ok")))

    assert run_flow(ctx, flow) == "ok"


@pytest.mark.timeout(10)
@pytest.mark.parametrize(
    "call",
    [
        lambda ctx: ctx.sleep("1m"),
        lambda ctx: ctx.invoke(charge, "order-1"),
    ],
    ids=["sleep", "invoke"],
)
def test_a_flow_polling_a_sleep_or_invoke_with_sleep_0_gets_its_result(client, call):
    ctx = DurableFlowContext(client, flow_input())

    async def flow():
        await _poll(asyncio.create_task(call(ctx)))
        return "done"

    assert run_flow(ctx, flow) == "done"
    assert waits(client) == [([0], 1)]


@pytest.mark.timeout(10)
def test_cancel_stops_a_flow_that_never_stops_yielding(client):
    ctx = DurableFlowContext(client, flow_input())
    spinning = threading.Event()

    async def flow():
        while True:
            spinning.set()
            await asyncio.sleep(0)

    def cancel():
        spinning.wait(5)
        ctx._cancel_steps()

    canceller = threading.Thread(target=cancel)
    canceller.start()
    try:
        with pytest.raises(asyncio.CancelledError):
            run_flow(ctx, flow)
    finally:
        canceller.join()


@pytest.mark.timeout(10)
def test_a_flow_polling_a_sleep_with_sleep_0_replays_its_batch(client):
    ctx = replay_ctx(client, [recorded_sleep(0, 60_000, batch=1)])

    async def flow():
        await _poll(asyncio.create_task(ctx.sleep("1m")))
        return await ctx.step("receipt", lambda: "sent")

    assert run_flow(ctx, flow) == "sent"
    client.wait.assert_not_called()


@pytest.mark.timeout(10)
def test_a_flow_that_returns_while_a_task_starts_a_step_waits_for_it(client):
    ctx = DurableFlowContext(client, flow_input())

    async def flow():
        # The task gets as far as the step's first yield in the turn the
        # flow returns in.
        task = asyncio.create_task(ctx.step("background", lambda: "done"))
        await asyncio.sleep(0)
        del task
        return "returned"

    assert run_flow(ctx, flow) == "returned"
    assert [r["kind"] for r in requests(client)] == ["start", "complete"]


@pytest.mark.timeout(10)
def test_tasks_a_returned_flow_left_yielding_are_torn_down(client):
    ctx = DurableFlowContext(client, flow_input())

    async def spin():
        while True:
            await asyncio.sleep(0)

    async def flow():
        asyncio.create_task(spin())
        return "returned"

    assert run_flow(ctx, flow) == "returned"
