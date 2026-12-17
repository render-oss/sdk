"""ctx.invoke: run a registered task as its own run and wait for its result."""

from __future__ import annotations

import asyncio
import base64
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from render.client.errors import (
    ClientError,
    DeterminismError,
    FlowBadRequestError,
    FlowCancelledError,
    FlowNestedStepError,
    StepError,
    TerminalFlowError,
)
from render.workflows._models.step import StepError as WireStepError
from render.workflows._models.step import StepKey
from render.workflows._models.subtask import RunSubtaskResponse
from render.workflows._models.task import DeterminismKind
from render.workflows._models.wait import FinishedStep, WaitResult
from render.workflows.app import Workflows
from render.workflows.client import UDSClient
from render.workflows.durable_context import DurableFlowContext, FlowSuspended
from render.workflows.tests.test_flow import encoded, flow_input, replay_ctx

T0 = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
app = Workflows()


@app.task
def charge(ctx, order_id: str) -> str:
    return order_id


@app.flow
async def fulfill(ctx, order_id: str) -> str:
    return order_id


def recorded_invoke(
    seq, args, *, done_at=None, output=None, error=None, batch=None, task_name="charge"
):
    step: dict[str, Any] = {
        "step_key": {"seq": seq},
        "type": "invoked",
        "task_name": task_name,
        "workflow_attempt": 0,
        "input": encoded(args),
        "started_at": T0.isoformat(),
    }
    if done_at is not None:
        step["completed_at"] = done_at.isoformat()
        if error is not None:
            step["error"] = error
        else:
            step["output"] = encoded(output)
    if batch is not None:
        step["completion_batch"] = batch
    return step


def finished(seq, *, output=None, error=None):
    return WaitResult(
        action="proceed",
        finished=(
            FinishedStep(
                step_key=StepKey(seq=seq),
                output=json.dumps(output) if error is None else None,
                error=error,
            ),
        ),
    )


def waits(client) -> list[list[int]]:
    return [[key.seq for key in c.args[0]] for c in client.wait.call_args_list]


@pytest.fixture
def client(mocker):
    mock = mocker.create_autospec(UDSClient, spec_set=True)
    mock.run_flow_subtask.side_effect = lambda request: RunSubtaskResponse(
        task_run_id=f"child-{request.step_key.seq}"
    )
    return mock


def subtask_requests(client) -> list[dict[str, Any]]:
    return [call.args[0].to_dict() for call in client.run_flow_subtask.call_args_list]


@pytest.mark.asyncio
async def test_invoke_starts_the_task_by_step_key_and_waits_on_it(client):
    client.wait.return_value = finished(0, output=["paid"])
    ctx = DurableFlowContext(client, flow_input())

    assert await ctx.invoke(charge, "o-1") == "paid"

    [request] = subtask_requests(client)
    assert request["task_name"] == "charge"
    assert request["step_key"] == {"seq": 0, "sub_key": ""}
    assert json.loads(base64.b64decode(request["input"])) == ["o-1"]
    assert "idempotency_key" not in request
    assert waits(client) == [[0]]


@pytest.mark.asyncio
async def test_the_flow_waits_for_an_invoked_task_before_its_next_step(client):
    order: list[str] = []

    def wait(targets, batch):
        order.append("wait")
        return finished(0, output=["paid"])

    client.wait.side_effect = wait
    client.step_start.side_effect = lambda _: order.append("step")
    ctx = DurableFlowContext(client, flow_input())

    await ctx.invoke(charge, "o-1")
    await ctx.step("after", lambda: None)

    assert order == ["wait", "step"]


@pytest.mark.asyncio
async def test_an_open_task_suspends_the_attempt(client):
    client.wait.return_value = WaitResult(action="suspending")
    ctx = DurableFlowContext(client, flow_input())

    with pytest.raises(FlowSuspended):
        await ctx.invoke(charge, "o-1")
    assert waits(client) == [[0]]


@pytest.mark.asyncio
async def test_replay_returns_a_finished_task_without_starting_or_waiting(client):
    ctx = replay_ctx(client, [recorded_invoke(0, ["o-1"], done_at=T0, output=["paid"])])

    assert await ctx.invoke(charge, "o-1") == "paid"
    client.run_flow_subtask.assert_not_called()
    client.wait.assert_not_called()


@pytest.mark.asyncio
async def test_replay_waits_on_a_running_task_by_its_step_key(client):
    client.wait.return_value = finished(0, output=["paid"])
    ctx = replay_ctx(client, [recorded_invoke(0, ["o-1"])])

    assert await ctx.invoke(charge, "o-1") == "paid"
    client.run_flow_subtask.assert_not_called()
    assert waits(client) == [[0]]


@pytest.mark.asyncio
async def test_replay_starts_a_step_history_doesnt_have(client):
    client.wait.return_value = finished(1, output=["b"])
    ctx = replay_ctx(client, [recorded_invoke(0, ["a"], done_at=T0, output=["a"])])

    assert await ctx.invoke(charge, "a") == "a"
    assert await ctx.invoke(charge, "b") == "b"
    assert [r["step_key"]["seq"] for r in subtask_requests(client)] == [1]


@pytest.mark.asyncio
async def test_a_failed_task_raises_the_same_catchable_error_live_and_on_replay(client):
    error = WireStepError(name="TaskError", message="card declined")
    client.wait.return_value = finished(0, error=error)
    ctx = DurableFlowContext(client, flow_input())
    with pytest.raises(StepError) as live:
        await ctx.invoke(charge, "o-1")

    replay = replay_ctx(
        client,
        [
            recorded_invoke(
                0,
                ["o-1"],
                done_at=T0 + timedelta(seconds=5),
                error={"name": "TaskError", "message": "card declined"},
            )
        ],
    )
    with pytest.raises(StepError) as replayed:
        await replay.invoke(charge, "o-1")

    for raised in (live.value, replayed.value):
        assert str(raised) == "Step 'charge' failed with TaskError: card declined"
    assert live.value.error_name == replayed.value.error_name == "TaskError"
    assert live.value.step_key == replayed.value.step_key
    # A caught task failure doesn't stop the run.
    assert ctx.run_failure is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "recorded, kind",
    [
        (recorded_invoke(0, ["o-2"]), DeterminismKind.INPUT_HASH),
        ({**recorded_invoke(0, ["o-1"]), "input": None}, DeterminismKind.INPUT_HASH),
        ({**recorded_invoke(0, ["o-1"]), "type": "inline"}, DeterminismKind.TYPE),
    ],
    ids=["other-args", "missing-input", "inline"],
)
async def test_a_diverging_invoke_is_a_determinism_error(client, recorded, kind):
    ctx = replay_ctx(client, [recorded])

    with pytest.raises(DeterminismError) as raised:
        await ctx.invoke(charge, "o-1")
    assert raised.value.details.kind is kind
    assert raised.value.details.actual == 'invoked charge("o-1")'
    client.run_flow_subtask.assert_not_called()


@pytest.mark.parametrize("replayed", [False, True], ids=["live", "replay"])
def test_an_output_not_in_a_one_item_list_fails_the_run_even_if_caught(
    client, replayed
):
    if replayed:
        ctx = replay_ctx(
            client, [recorded_invoke(0, ["o-1"], done_at=T0, output=["a", "b"])]
        )
    else:
        client.wait.return_value = finished(0, output=["a", "b"])
        ctx = DurableFlowContext(client, flow_input())

    async def flow():
        try:
            await ctx.invoke(charge, "o-1")
        except Exception:
            return "swallowed"

    with (
        pytest.raises(TerminalFlowError, match=r"ctx.invoke\(charge\): unexpected"),
        ctx,
    ):
        assert asyncio.run(flow()) == "swallowed"


@pytest.mark.asyncio
async def test_invoking_inside_a_step_fails_the_run(client):
    ctx = DurableFlowContext(client, flow_input())

    with pytest.raises(FlowNestedStepError):
        await ctx.step("nested", lambda: ctx.invoke(charge, "o-1"))
    client.run_flow_subtask.assert_not_called()


@pytest.mark.asyncio
async def test_unencodable_arguments_fail_the_run_without_starting(client):
    ctx = DurableFlowContext(client, flow_input())

    with pytest.raises(TerminalFlowError, match="can't be encoded"):
        await ctx.invoke(charge, object())
    assert ctx.run_failure is not None
    client.run_flow_subtask.assert_not_called()


@pytest.mark.asyncio
async def test_keyword_arguments_are_rejected(client):
    ctx = DurableFlowContext(client, flow_input())

    with pytest.raises(TypeError, match="positionally"):
        await ctx.invoke(charge, order_id="o-1")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "json_body, error",
    [
        (None, FlowCancelledError),
        ({"code": "run_cancelled"}, FlowCancelledError),
        ({"code": "step_conflict"}, FlowBadRequestError),
    ],
    ids=["no-code", "run-cancelled", "other-code"],
)
async def test_a_rejected_start_stops_the_attempt(client, json_body, error):
    client.run_flow_subtask.side_effect = ClientError(
        "run subtask failed with status 409", status_code=409, json_body=json_body
    )
    ctx = DurableFlowContext(client, flow_input())

    with pytest.raises(error):
        await ctx.invoke(charge, "o-1")
    assert isinstance(ctx.run_failure, error)


@pytest.mark.asyncio
async def test_invoke_starts_the_task_before_the_flow_awaits_it(client):
    client.wait.return_value = finished(0, output=["paid"])
    ctx = DurableFlowContext(client, flow_input())

    result = ctx.invoke(charge, "o-1")
    assert [r["step_key"]["seq"] for r in subtask_requests(client)] == [0]
    client.wait.assert_not_called()

    assert await result == "paid"
    assert waits(client) == [[0]]


@pytest.mark.asyncio
@pytest.mark.filterwarnings("ignore:coroutine .* was never awaited")
async def test_a_ctx_call_after_an_unawaited_invoke_fails_the_run(client):
    ctx = DurableFlowContext(client, flow_input())

    ctx.invoke(charge, "o-1")
    with pytest.raises(TerminalFlowError, match=r"Step 0 \('charge'\) is still open"):
        await ctx.step("after", lambda: None)
    assert ctx.run_failure is not None
    client.step_start.assert_not_called()


@pytest.mark.filterwarnings("ignore:coroutine .* was never awaited")
def test_a_flow_that_returns_before_awaiting_an_invoke_fails_the_run(client):
    ctx = DurableFlowContext(client, flow_input())

    with (
        pytest.raises(TerminalFlowError, match=r"before awaiting step 0 \('charge'\)"),
        ctx,
    ):
        ctx.invoke(charge, "o-1")
    client.wait.assert_not_called()


# Child flows


@pytest.mark.asyncio
async def test_invoke_starts_a_child_flow_like_a_task(client):
    client.wait.return_value = finished(0, output=["shipped"])
    ctx = DurableFlowContext(client, flow_input())

    assert await ctx.invoke(fulfill, "o-1") == "shipped"

    [request] = subtask_requests(client)
    assert request["task_name"] == "fulfill"
    assert request["step_key"] == {"seq": 0, "sub_key": ""}
    assert json.loads(base64.b64decode(request["input"])) == ["o-1"]
    assert waits(client) == [[0]]


@pytest.mark.asyncio
async def test_replay_returns_a_finished_child_flow_without_starting_it(client):
    recorded = recorded_invoke(
        0, ["o-1"], done_at=T0, output=["shipped"], task_name="fulfill"
    )
    ctx = replay_ctx(client, [recorded])

    assert await ctx.invoke(fulfill, "o-1") == "shipped"
    client.run_flow_subtask.assert_not_called()
    client.wait.assert_not_called()


@pytest.mark.asyncio
async def test_replay_of_a_child_flow_matches_on_its_name(client):
    ctx = replay_ctx(client, [recorded_invoke(0, ["o-1"], done_at=T0, output=["x"])])

    with pytest.raises(DeterminismError) as exc_info:
        await ctx.invoke(fulfill, "o-1")
    assert exc_info.value.details.kind is DeterminismKind.INPUT_HASH
    assert exc_info.value.details.actual == 'invoked fulfill("o-1")'
    client.run_flow_subtask.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        WireStepError(name="TaskError", message="out of stock"),
        WireStepError(name="Canceled", message="the run was canceled"),
    ],
    ids=["failed", "canceled"],
)
async def test_a_failed_child_flow_raises_a_catchable_step_error(client, error):
    client.wait.return_value = finished(0, error=error)
    ctx = DurableFlowContext(client, flow_input())

    with pytest.raises(StepError) as exc_info:
        await ctx.invoke(fulfill, "o-1")

    assert exc_info.value.error_name == error.name
    assert ctx.run_failure is None
