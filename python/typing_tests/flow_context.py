"""What FlowContext.invoke and step promise to callers, asserted against mypy.

Never executed. See README.md in this directory.
"""

from typing import Any

from typing_extensions import assert_type

from render import FlowContext, Retry, TaskContext, Workflows

app = Workflows()


@app.task
def charge(ctx: TaskContext, order_id: str) -> str:
    return order_id


def sync_step(order_id: str, total: int, express: bool) -> dict[str, int]:
    return {order_id: total}


def sum_totals(totals: list[float]) -> float:
    return sum(totals)


async def steps_return_their_results(ctx: FlowContext) -> None:
    retry = Retry(max_retries=3, wait_duration_ms=100)
    assert_type(
        await ctx.step("sync_step", sync_step, "o-1", 30, True, retry=retry),
        dict[str, int],
    )
    assert_type(await ctx.step("total", sum_totals, [1.5, 2.0]), float)
    assert_type(await ctx.step("x", lambda: "x", retry=retry), str)


async def async_step(order_id: str) -> dict[str, int]:
    return {order_id: 1}


async def async_steps_return_their_awaited_results(ctx: FlowContext) -> None:
    assert_type(await ctx.step("async_step", async_step, "o-1"), dict[str, int])


async def a_registered_task_runs_through_invoke(ctx: FlowContext) -> None:
    assert_type(await ctx.invoke(charge, "o-1"), str)
    ctx.invoke(sync_step, "o-1", 30, True)  # type: ignore[arg-type]
    await ctx.step("charge", charge, "o-1")  # type: ignore[call-overload]


@app.flow
async def fulfill(ctx: FlowContext, order_id: str) -> int:
    return len(order_id)


async def a_registered_flow_runs_through_invoke(ctx: FlowContext) -> None:
    assert_type(await ctx.invoke(fulfill, "o-1"), int)
    ctx.invoke(fulfill, 1)  # type: ignore[arg-type]


@app.flow
async def flows_are_async(ctx: FlowContext, order_id: str) -> str:
    return await ctx.step("charge", lambda: order_id)


@app.flow  # type: ignore[arg-type]
def sync_flows_are_rejected(ctx: FlowContext) -> None:
    pass


async def sleeps_return_none(ctx: FlowContext) -> None:
    assert_type(await ctx.sleep("5s"), None)


async def signals_return_their_payload(ctx: FlowContext) -> None:
    assert_type(await ctx.wait_for_signal("approval"), Any)


def metadata_is_typed_and_read_only(ctx: FlowContext) -> None:
    assert_type(ctx.metadata.flow_run_id, str)
    assert_type(ctx.metadata.root_flow_run_id, str)
    assert_type(ctx.metadata.parent_flow_run_id, str | None)
    ctx.metadata.flow_run_id = "frn-other"  # type: ignore[misc]
