"""Keep the public examples executable against the durability SDK."""

import asyncio
import contextlib
import copy
import json
from datetime import datetime, timezone

import httpx2
import pytest

from example.flow import main
from render.workflows._models.history import History
from render.workflows._models.step import StepKey
from render.workflows._models.task import InputResponse
from render.workflows._models.wait import FinishedStep, WaitResult
from render.workflows._utils import clock
from render.workflows.client import UDSClient
from render.workflows.durable_context import DurableFlowContext, FlowSuspended


def woken(seq):
    return WaitResult(action="proceed", finished=(FinishedStep(StepKey(seq=seq)),))


def context(client, history=None, attempt=0):
    return DurableFlowContext(
        client,
        InputResponse(
            task_name="example",
            input_="",
            task_run_id="trn-example",
            is_workflow=True,
            attempt=attempt,
            history=history if history is not None else History(),
        ),
    )


@pytest.fixture
def client(mocker):
    return mocker.create_autospec(UDSClient, spec_set=True)


def test_inline_retry_stays_in_one_flow_attempt(client, mocker):
    sleep = mocker.patch("render.workflows.durable_context.time.sleep")
    mocker.patch.object(
        clock, "now", return_value=datetime(2026, 1, 2, tzinfo=timezone.utc)
    )
    with context(client) as ctx:
        assert asyncio.run(main.inline_retry.func(ctx)) == 3

    assert client.step_start.call_count == 1
    assert client.step_complete.call_count == 1
    assert [c.args[0].attempt for c in client.step_attempt.call_args_list] == [0, 1]
    assert [c.args[0] for c in sleep.call_args_list] == [0.1, 0.2]


def test_replay_reuses_completed_step(client, mocker):
    history = History()
    sleep = mocker.patch("render.workflows.durable_context.time.sleep")
    log_attempt = mocker.spy(main.logger, "info")

    with context(client, history) as ctx:
        assert asyncio.run(main.inline_retry.func(ctx)) == 3

    assert log_attempt.call_count == 3
    assert len(history.steps) == 1
    assert history.steps[0].completed_at is not None
    client.reset_mock()
    sleep.reset_mock()
    log_attempt.reset_mock()

    # Supply recorded history directly; this doesn't exercise backend recovery.
    with context(client, copy.deepcopy(history), attempt=1) as recovered:
        assert asyncio.run(main.inline_retry.func(recovered)) == 3

    log_attempt.assert_not_called()
    sleep.assert_not_called()
    client.step_start.assert_not_called()
    client.step_attempt.assert_not_called()
    client.step_complete.assert_not_called()


def test_retry_counter_resets_for_each_flow_run(client, mocker):
    mocker.patch("render.workflows.durable_context.time.sleep")
    for _ in range(2):
        client.reset_mock()
        with context(client) as ctx:
            assert asyncio.run(main.inline_retry.func(ctx)) == 3
        assert [c.args[0].attempt for c in client.step_attempt.call_args_list] == [0, 1]


def test_each_sleep_suspends_and_the_next_attempt_replays_past_it(client, mocker):
    history = History()
    sends = mocker.spy(main, "send_email")
    client.step_sleep.return_value = None
    client.wait.return_value = WaitResult(action="suspending")

    with pytest.raises(FlowSuspended), context(client, history) as ctx:
        asyncio.run(main.remind_to_finish_signup.func(ctx, "ada@example.com"))
    assert [c.args[1] for c in sends.call_args_list] == ["welcome"]

    # Once the wake time passes, /wait answers the open sleep as finished.
    client.wait.side_effect = [woken(1), WaitResult(action="suspending")]
    sends.reset_mock()
    with pytest.raises(FlowSuspended), context(client, history, attempt=1) as ctx:
        asyncio.run(main.remind_to_finish_signup.func(ctx, "ada@example.com"))
    assert [c.args[1] for c in sends.call_args_list] == ["reminder"]

    client.wait.side_effect = [woken(3)]
    sends.reset_mock()
    with context(client, history, attempt=2) as ctx:
        assert asyncio.run(
            main.remind_to_finish_signup.func(ctx, "ada@example.com")
        ) == ("last_reminder:ada@example.com")
    assert [c.args[1] for c in sends.call_args_list] == ["last_reminder"]

    sleeps = [c.args[0] for c in client.step_sleep.call_args_list]
    assert [(r.step_key.seq, r.duration_ms) for r in sleeps] == [
        (1, 86_400_000),
        (1, 86_400_000),
        (3, 518_400_000),
        (3, 518_400_000),
    ]


def reviewed(seq, decision):
    """/wait answers the signal step with its payload, encoded like a task
    result."""
    return WaitResult(
        action="proceed",
        finished=(FinishedStep(StepKey(seq=seq), output=json.dumps([decision])),),
    )


@pytest.mark.parametrize(
    "decision, result",
    [
        ({"approved": True}, "post-1:published"),
        ({"approved": False}, "post-1:archived"),
        (None, "post-1:archived"),
    ],
)
def test_review_suspends_until_the_signal_arrives(client, mocker, decision, result):
    history = History()
    requests = mocker.spy(main, "request_review")
    client.step_signal.return_value = None
    client.wait.return_value = WaitResult(action="suspending")

    with pytest.raises(FlowSuspended), context(client, history) as ctx:
        asyncio.run(main.publish_after_review.func(ctx, "post-1"))
    assert requests.call_count == 1

    # Once the reviewer signals the run, /wait answers the open signal step.
    client.wait.return_value = reviewed(1, decision)
    with context(client, history, attempt=1) as ctx:
        assert asyncio.run(main.publish_after_review.func(ctx, "post-1")) == result
    assert requests.call_count == 1
    # The replay waits on the open signal step without registering it again.
    signals = [c.args[0].signal_channel for c in client.step_signal.call_args_list]
    assert signals == ["review"]


@contextlib.contextmanager
def status_transport(handler):
    main.use_status_transport(httpx2.MockTransport(handler))
    try:
        yield
    finally:
        main.use_status_transport(None)


def test_check_services_runs_its_async_steps_on_one_loop(client):
    requested = []
    loops = set()

    def status(request: httpx2.Request) -> httpx2.Response:
        requested.append(request.url.path)
        loops.add(asyncio.get_running_loop())
        name = request.url.path.rsplit("/", 1)[-1]
        return httpx2.Response(200, json={"status": "down" if name == "db" else "up"})

    with status_transport(status), context(client) as ctx:
        assert asyncio.run(main.check_services.func(ctx, ["api", "db"])) == "down: db"

    assert requested == ["/services/api", "/services/db"]
    assert len(loops) == 1
    assert client.step_complete.call_count == 3
