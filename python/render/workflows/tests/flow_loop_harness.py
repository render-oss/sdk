"""Run a test's flow on a flow loop.

``run_flow`` runs a flow as the executor does, through its driver.

``on_flow_loop`` runs a test body that awaits ctx calls directly, often on
several contexts in turn, as the flow: at each block point the harness
settles the next batch of whichever context the body is waiting on.

Where the driver would stop the attempt (a run failure, a suspension or a
cancel), the harness instead raises that error from the awaited ctx call, so
a test can assert on it with pytest.raises. Production flows see
CancelledError during teardown instead.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Coroutine
from typing import Any
from unittest import mock

from render.workflows._flow_loop import _FlowLoop
from render.workflows._models.subtask import RunSubtaskResponse
from render.workflows._models.wait import FinishedStep, WaitResult
from render.workflows._utils.step_journal import RunFailure
from render.workflows.client import UDSClient
from render.workflows.durable_context import DurableFlowContext
from render.workflows.executor import _run_flow


def flow_client(mocker: Any) -> Any:
    """A mock UDS client whose /wait finishes every target and whose invokes
    start child-<seq>."""
    mock = mocker.create_autospec(UDSClient, spec_set=True)
    mock.run_flow_subtask.side_effect = lambda request: RunSubtaskResponse(
        task_run_id=f"child-{request.step_key.seq}"
    )
    mock.wait.side_effect = lambda targets, batch: WaitResult(
        action="proceed",
        finished=tuple(FinishedStep(step_key=key) for key in targets),
    )
    return mock


def run_flow(
    ctx: DurableFlowContext, flow: Callable[[], Coroutine[Any, Any, Any]]
) -> Any:
    return _run_flow(lambda ctx: flow(), ctx, [])


def waits(client: Any) -> list[tuple[list[int], int]]:
    """Each /wait's target seqs and batch number, in the order sent."""
    return [
        ([key.seq for key in c.args[0]], c.args[1]) for c in client.wait.call_args_list
    ]


def must_not_run(*args: Any) -> Any:
    raise AssertionError("a recorded step ran again")


def run_on_flow_loop(
    body: Coroutine[Any, Any, Any], contexts: list[DurableFlowContext] | None = None
) -> Any:
    """Run the body as a flow. It may use the contexts given, such as from
    fixtures, and any it creates."""
    contexts = list(contexts or ())
    init = DurableFlowContext.__init__

    def tracking_init(self: DurableFlowContext, *args: Any, **kwargs: Any) -> None:
        init(self, *args, **kwargs)
        contexts.append(self)

    loop = _FlowLoop(RunFailure())
    with mock.patch.object(DurableFlowContext, "__init__", tracking_init):
        main = loop.create_task(body)
        try:
            while True:
                loop.run_ready()
                if main.done():
                    break
                blocked = [
                    c for c in contexts if c._driver._running or c._driver._waiting
                ]
                if not blocked:
                    main.cancel()
                    loop.run_ready()
                    raise AssertionError(
                        "the test awaits something other than a ctx call"
                    )
                ctx = blocked[-1]
                if not ctx._driver._settle_next_batch():
                    _stop_awaiting(ctx)
        finally:
            for task in list(loop._tasks):
                task.cancel()
            loop.run_ready()
            loop.close()
    return main.result()


def _stop_awaiting(ctx: DurableFlowContext) -> None:
    """Raise the attempt's stop from every ctx call the test awaits."""
    error = ctx.run_failure
    driver = ctx._driver
    waiters = [w for _, w in driver._waiting.values()] + list(driver._running.values())
    for waiter in waiters:
        if waiter.done():
            continue
        if error is None:
            waiter.cancel()
        else:
            waiter.set_exception(error)


def on_flow_loop(
    test: Callable[..., Coroutine[Any, Any, Any]],
) -> Callable[..., Any]:
    """Run an async test on a flow loop, in place of pytest.mark.asyncio."""

    @functools.wraps(test)
    def run(*args: Any, **kwargs: Any) -> Any:
        given = [
            a for a in (*args, *kwargs.values()) if isinstance(a, DurableFlowContext)
        ]
        return run_on_flow_loop(test(*args, **kwargs), given)

    return run
