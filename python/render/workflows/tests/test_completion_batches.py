from __future__ import annotations

import json

import pytest

from render.client.errors import DeterminismError
from render.workflows._models.step import StepKey
from render.workflows._models.subtask import RunSubtaskResponse
from render.workflows._models.wait import FinishedStep, WaitResult
from render.workflows._utils import serializers
from render.workflows.client import UDSClient
from render.workflows.durable_context import FlowSuspended
from render.workflows.tests.test_flow import recorded_sleep, replay_ctx
from render.workflows.tests.test_flow_invoke import T0, charge, recorded_invoke


def finish_targets(targets, batch):
    """/wait finishes each target, with the batch number as its task result."""
    return WaitResult(
        action="proceed",
        finished=tuple(
            FinishedStep(step_key=key, output=json.dumps([batch])) for key in targets
        ),
    )


def waits(client) -> list[tuple[list[int], int]]:
    return [
        ([key.seq for key in c.args[0]], c.args[1]) for c in client.wait.call_args_list
    ]


@pytest.fixture
def client(mocker):
    mock = mocker.create_autospec(UDSClient, spec_set=True)
    mock.run_flow_subtask.side_effect = lambda request: RunSubtaskResponse(
        task_run_id=f"child-{request.step_key.seq}"
    )
    mock.wait.side_effect = finish_targets
    return mock


@pytest.mark.asyncio
async def test_each_wait_sends_the_next_batch_number(client):
    ctx = replay_ctx(client, [])

    assert await ctx.invoke(charge, "a") == 1
    await ctx.sleep("1m")
    # Inline steps finish without /wait, so they take no batch.
    await ctx.step("between", lambda: None)
    assert await ctx.invoke(charge, "b") == 3

    assert waits(client) == [([0], 1), ([1], 2), ([3], 3)]


def test_a_retried_wait_sends_the_same_batch_number(mocker, tmp_path):
    mocker.patch("render.workflows.client.time.sleep")
    request = mocker.patch(
        "render.workflows.client.request_json_sync",
        side_effect=[
            TimeoutError("timed out"),
            {
                "action": "proceed",
                "results": [{"step_key": {"seq": 0}, "resolved": True}],
            },
        ],
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    client.wait([StepKey(seq=0)], 7)

    bodies = [c.kwargs["body"] for c in request.call_args_list]
    assert [body["completion_batch"] for body in bodies] == [7, 7]


@pytest.mark.asyncio
async def test_a_stamped_replay_sends_no_wait_until_history_runs_out(client):
    ctx = replay_ctx(
        client,
        [
            recorded_invoke(0, ["a"], done_at=T0, output=["paid a"], batch=1),
            recorded_sleep(1, 60_000, batch=2),
            recorded_invoke(2, ["b"], done_at=T0, output=["paid b"], batch=3),
        ],
    )

    assert await ctx.invoke(charge, "a") == "paid a"
    await ctx.sleep("1m")
    assert await ctx.invoke(charge, "b") == "paid b"
    assert await ctx.invoke(charge, "c") == 4

    assert waits(client) == [([3], 4)]
    client.step_sleep.assert_not_called()
    assert [c.args[0].step_key.seq for c in client.run_flow_subtask.call_args_list] == [
        3
    ]


@pytest.mark.asyncio
async def test_batch_numbers_continue_from_the_highest_recorded_batch(client):
    # One recorded batch numbered 5, so counting batches would give 2.
    ctx = replay_ctx(client, [recorded_sleep(0, 60_000, batch=5)])

    await ctx.sleep("1m")
    await ctx.sleep("1m")

    assert waits(client) == [([1], 6)]


@pytest.mark.asyncio
async def test_a_replay_settles_unstamped_steps_at_their_call(client):
    ctx = replay_ctx(
        client,
        [
            recorded_invoke(0, ["a"], done_at=T0, output=["paid a"]),
            recorded_sleep(1, 60_000),
        ],
    )

    assert await ctx.invoke(charge, "a") == "paid a"
    await ctx.sleep("1m")
    await ctx.sleep("1m")

    assert waits(client) == [([2], 1)]


@pytest.mark.asyncio
async def test_a_run_that_spans_the_deploy_replays_both_kinds_of_step(client):
    ctx = replay_ctx(
        client,
        [
            recorded_invoke(0, ["a"], done_at=T0, output=["paid a"]),
            recorded_sleep(1, 60_000, batch=1),
            recorded_invoke(2, ["b"], done_at=T0, output=["paid b"]),
            recorded_sleep(3, 60_000, batch=2),
        ],
    )

    assert await ctx.invoke(charge, "a") == "paid a"
    await ctx.sleep("1m")
    assert await ctx.invoke(charge, "b") == "paid b"
    await ctx.sleep("1m")
    await ctx.sleep("1m")

    assert waits(client) == [([4], 3)]


@pytest.mark.asyncio
async def test_a_replay_waits_on_an_open_step_after_the_recorded_batches(client):
    ctx = replay_ctx(
        client,
        [
            recorded_sleep(0, 60_000, batch=1),
            recorded_invoke(1, ["a"]),
        ],
    )

    await ctx.sleep("1m")
    assert await ctx.invoke(charge, "a") == 2

    assert waits(client) == [([1], 2)]
    client.run_flow_subtask.assert_not_called()


@pytest.mark.parametrize(
    "steps",
    [
        [
            recorded_invoke(0, ["a"], done_at=T0, output=["paid a"], batch=2),
            recorded_invoke(1, ["b"], done_at=T0, output=["paid b"], batch=1),
        ],
        [
            recorded_invoke(0, ["a"], done_at=T0, output=["paid a"], batch=1),
            recorded_invoke(1, ["b"], done_at=T0, output=["paid b"], batch=1),
        ],
        [
            recorded_invoke(0, ["a"]),
            recorded_invoke(1, ["b"], done_at=T0, output=["paid b"], batch=1),
        ],
    ],
    ids=["out-of-order", "shared-batch", "open-before-batch"],
)
@pytest.mark.asyncio
async def test_a_batch_that_doesnt_name_the_awaited_step_is_a_determinism_error(
    client, steps
):
    ctx = replay_ctx(client, steps)

    with pytest.raises(DeterminismError):
        await ctx.invoke(charge, "a")
    # Catching the error doesn't clear the run failure.
    assert isinstance(ctx.run_failure, DeterminismError)
    client.wait.assert_not_called()


@pytest.mark.asyncio
async def test_a_suspending_wait_doesnt_use_a_batch_number(client):
    client.wait.side_effect = None
    client.wait.return_value = WaitResult(action="suspending")
    history = [recorded_sleep(0, 60_000, batch=1)]

    first = replay_ctx(client, [*history, recorded_sleep(1, 60_000, done=False)])
    await first.sleep("1m")
    with pytest.raises(FlowSuspended):
        await first.sleep("1m")

    client.wait.side_effect = finish_targets
    second = replay_ctx(client, [*history, recorded_sleep(1, 60_000, done=False)])
    await second.sleep("1m")
    await second.sleep("1m")

    assert waits(client) == [([1], 2), ([1], 2)]


@pytest.mark.asyncio
async def test_a_served_batch_settles_every_step_it_completed(client):
    # The one-call guard stops a flow holding two steps at once, so this
    # starts them through the internals, releasing the slot after each, to
    # cover batches with several steps.
    ctx = replay_ctx(
        client,
        [
            recorded_invoke(0, ["a"], done_at=T0, output=["paid a"], batch=1),
            recorded_invoke(1, ["b"], done_at=T0, output=["paid b"], batch=2),
            recorded_invoke(2, ["c"], done_at=T0, output=["paid c"], batch=2),
        ],
    )
    futures = []
    for arg in ["a", "b", "c"]:
        futures.append(ctx._start_invoke("charge", serializers.encode([arg])))
        ctx._open_step = None
    a, b, c = futures

    # Waiting on c serves batch 1, then batch 2, which settles b with it.
    assert await ctx._wait_for(c) == "paid c"
    assert a.done() and b.done()
    assert await ctx._wait_for(b) == "paid b"
    assert await ctx._wait_for(a) == "paid a"
    client.wait.assert_not_called()
