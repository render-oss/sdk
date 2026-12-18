"""ctx.wait_for_signal: wait for a signal sent to the run and return its payload."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import pytest

from render.client.errors import (
    ClientError,
    DeterminismError,
    FlowBadRequestError,
    FlowCancelledError,
    TerminalFlowError,
)
from render.workflows._models.step import StepKey
from render.workflows._models.task import DeterminismKind
from render.workflows._models.wait import FinishedStep, WaitResult
from render.workflows.client import UDSClient
from render.workflows.durable_context import DurableFlowContext, FlowSuspended
from render.workflows.tests.flow_loop_harness import on_flow_loop
from render.workflows.tests.test_flow import encoded, flow_input, replay_ctx

T0 = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


def recorded_signal(seq, channel="approval", *, done=False, output=None):
    step: dict[str, Any] = {
        "step_key": {"seq": seq},
        "type": "signal",
        "signal_channel": channel,
        "workflow_attempt": 0,
        "started_at": T0.isoformat(),
    }
    if done:
        step["completed_at"] = T0.isoformat()
        if output is not None:
            step["output"] = encoded(output)
    return step


def signalled(seq, output=None):
    """/wait answers the signal step as finished, with the payload encoded
    like a task result."""
    return WaitResult(
        action="proceed",
        finished=(
            FinishedStep(
                step_key=StepKey(seq=seq),
                output=json.dumps(output) if output is not None else None,
            ),
        ),
    )


@pytest.fixture
def client(mocker):
    return mocker.create_autospec(UDSClient, spec_set=True)


@pytest.fixture
def ctx(client):
    return DurableFlowContext(client, flow_input())


def signal_requests(client) -> list[dict[str, Any]]:
    return [c.args[0].to_dict() for c in client.step_signal.call_args_list]


@on_flow_loop
async def test_wait_for_signal_records_the_step_and_returns_the_payload(ctx, client):
    client.wait.return_value = signalled(0, [{"approved": True}])

    assert await ctx.wait_for_signal("approval") == {"approved": True}

    assert signal_requests(client) == [
        {"step_key": {"seq": 0, "sub_key": ""}, "signal_channel": "approval"}
    ]
    client.wait.assert_called_once_with([StepKey(seq=0)], 1)


@on_flow_loop
async def test_a_signal_without_a_payload_returns_none(ctx, client):
    client.wait.return_value = signalled(0)

    assert await ctx.wait_for_signal("approval") is None


@on_flow_loop
async def test_an_unsent_signal_suspends_the_attempt(ctx, client):
    client.wait.return_value = WaitResult(action="suspending")

    with pytest.raises(FlowSuspended):
        await ctx.wait_for_signal("approval")


@on_flow_loop
async def test_replay_returns_a_received_signal_without_recording_or_waiting(client):
    ctx = replay_ctx(client, [recorded_signal(0, done=True, output=["yes"])])

    assert await ctx.wait_for_signal("approval") == "yes"
    client.step_signal.assert_not_called()
    client.wait.assert_not_called()


@on_flow_loop
async def test_replay_waits_on_an_open_signal_without_recording_it_again(client):
    client.wait.return_value = signalled(0, ["yes"])
    ctx = replay_ctx(client, [recorded_signal(0)])

    assert await ctx.wait_for_signal("approval") == "yes"
    client.step_signal.assert_not_called()
    client.wait.assert_called_once_with([StepKey(seq=0)], 1)


@pytest.mark.parametrize(
    "recorded, kind",
    [
        (recorded_signal(0, "other", done=True), DeterminismKind.INPUT_HASH),
        (recorded_signal(0, "other"), DeterminismKind.INPUT_HASH),
        (
            {
                "step_key": {"seq": 0},
                "type": "sleep",
                "workflow_attempt": 0,
                "input": encoded(5000),
                "started_at": T0.isoformat(),
            },
            DeterminismKind.TYPE,
        ),
    ],
    ids=["received-channel", "open-channel", "type"],
)
@on_flow_loop
async def test_a_diverging_signal_is_a_determinism_error(client, recorded, kind):
    ctx = replay_ctx(client, [recorded])

    with pytest.raises(DeterminismError) as raised:
        await ctx.wait_for_signal("approval")
    assert raised.value.details.kind is kind
    assert raised.value.details.actual == "signal approval()"
    # /wait targets only the step key, and renderd waits on the recorded
    # channel, so a changed channel must fail before the wait.
    client.step_signal.assert_not_called()
    client.wait.assert_not_called()


@pytest.mark.parametrize(
    "channel, error",
    [
        ("", ValueError),
        ("a/b", ValueError),
        ("x" * 129, ValueError),
        (42, TypeError),
    ],
)
@on_flow_loop
async def test_an_invalid_channel_is_rejected_before_recording(
    ctx, client, channel, error
):
    with pytest.raises(error, match="channel_name"):
        await ctx.wait_for_signal(channel)
    client.step_signal.assert_not_called()
    assert ctx._next_seq == 0


@on_flow_loop
async def test_a_payload_not_in_a_one_item_list_fails_the_run(ctx, client):
    client.wait.return_value = signalled(0, ["a", "b"])

    with pytest.raises(TerminalFlowError, match=r"ctx.wait_for_signal\(approval\)"):
        await ctx.wait_for_signal("approval")


@pytest.mark.parametrize(
    "json_body, error",
    [
        ({"code": "run_cancelled"}, FlowCancelledError),
        (None, FlowBadRequestError),
    ],
    ids=["cancelled", "rejected"],
)
@on_flow_loop
async def test_a_rejected_signal_stops_the_attempt(ctx, client, json_body, error):
    client.step_signal.side_effect = ClientError(
        "signal failed",
        status_code=409 if json_body else 400,
        json_body=json_body,
    )

    with pytest.raises(error):
        await ctx.wait_for_signal("approval")
    client.wait.assert_not_called()


@pytest.mark.parametrize("done", [False, True], ids=["open", "received"])
def test_a_flow_that_returns_before_a_recorded_signal_names_its_channel(client, done):
    ctx = replay_ctx(client, [recorded_signal(0, done=done, output=["yes"])])

    with pytest.raises(DeterminismError) as raised, ctx:
        pass
    assert raised.value.details.kind is DeterminismKind.TYPE
    assert raised.value.details.expected == "signal step approval"
