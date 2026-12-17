"""Execution contexts handed to every task and flow."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any, ParamSpec, Protocol, TypeVar, overload

from render.workflows._models.wire import Unset

if TYPE_CHECKING:
    from render.workflows._models.task import InputResponse
    from render.workflows.client import UDSClient
    from render.workflows.flow import FlowDefinition
    from render.workflows.task import Retry, TaskDefinition

P = ParamSpec("P")
R = TypeVar("R")


@dataclass(frozen=True)
class TaskRunMetadata:
    """Run IDs for one task execution.

    IDs are None when unavailable. The root ID is also None when the server
    sends an empty string. Root runs have no parent ID.
    """

    task_run_id: str | None = None
    root_task_run_id: str | None = None
    parent_task_run_id: str | None = None


class TaskContext(Protocol):
    """
    The first argument of every task.

    The context is how a task reaches the rest of the workflow system.
    """

    @property
    def metadata(self) -> TaskRunMetadata:
        """Read-only metadata for this execution, available without a request."""
        ...

    async def run(
        self, task: TaskDefinition[P, R], *args: P.args, **kwargs: P.kwargs
    ) -> R:
        """
        Run another task on its own compute and wait for its result.

        Args:
            task: The task to run.
            *args: Positional inputs for the task.
            **kwargs: Named inputs for the task. Cannot be combined with *args.

        Returns:
            The task's return value.

        Raises:
            TaskRunError: If the task run fails.
            TypeError: If ``task`` is a flow.
        """
        ...


@dataclass(frozen=True)
class FlowRunMetadata:
    """Run IDs for one flow run.

    A top-level flow is its own root and has no parent. A child flow, started
    with ``ctx.invoke``, has the ID of the flow that invoked it as its parent
    and shares that flow's root.
    """

    flow_run_id: str
    # Empty means this run is its own root, so `FlowRunMetadata(id)` from
    # before child flows still describes a top-level flow.
    root_flow_run_id: str = ""
    parent_flow_run_id: str | None = None

    def __post_init__(self) -> None:
        if not self.root_flow_run_id:
            object.__setattr__(self, "root_flow_run_id", self.flow_run_id)


class FlowContext(Protocol):
    """
    The first argument of every flow.

    Every call on it is a durable step, and every call must be awaited.
    Flow code must make the same ``ctx`` calls in the same order with the
    same inputs on every replay, so put anything non-deterministic, such as
    I/O, clocks or random values, inside a step. Awaiting anything other
    than a ``ctx`` call in flow code isn't supported.

    - ``await ctx.step(...)`` runs its function inline and returns its
      result once it finishes.
    - ``await ctx.sleep(...)`` sleeps as a step and returns once the sleep
      is over.
    - ``await ctx.invoke(...)`` runs a registered task or flow as its own
      run and returns its result once that run finishes.
    - ``await ctx.wait_for_signal(...)`` waits for a signal sent to the run
      and returns its payload.

    A flow runs one ``ctx`` call at a time: await each call before making
    the next. A call made while another is open, such as from
    ``asyncio.gather``, ``asyncio.TaskGroup`` or ``create_task``, fails the
    run.

    The flow runs on an event loop of its own in a worker thread.
    """

    @property
    def metadata(self) -> FlowRunMetadata: ...

    def invoke(
        self,
        task: TaskDefinition[P, R] | FlowDefinition[P, R],
        *args: P.args,
        **kwargs: P.kwargs,
    ) -> Awaitable[R]:
        """
        Run a registered task or flow as its own run, as a step, and return
        its result.

        A flow runs as a child flow run, with this flow as its parent. The
        run starts when ``invoke`` is called. Await the result before the
        next ``ctx`` call: a ``ctx`` call made first, or a flow that returns
        first, fails the run.

        If the run is still going, the attempt may suspend here, and the
        flow replays from the start once the run finishes. A replay returns
        or raises what the first run did, and doesn't start the run again.

        Args:
            task: The task or flow to run.
            *args: Positional inputs for the task or flow. Keyword inputs
                aren't supported.

        Returns:
            The task's or flow's return value.

        Raises:
            StepError: The task or flow failed for good or was canceled.
                The flow can catch it.
        """
        ...

    @overload
    async def step(
        self,
        name: str,
        fn: Callable[..., Awaitable[R]],
        /,
        *args: Any,
        retry: Retry | None = None,
    ) -> R: ...

    @overload
    async def step(
        self,
        name: str,
        fn: Callable[..., R],
        /,
        *args: Any,
        retry: Retry | None = None,
    ) -> R: ...

    async def step(
        self,
        name: str,
        fn: Callable[..., Any],
        /,
        *args: Any,
        retry: Retry | None = None,
    ) -> Any:
        """
        Run a plain function as an inline step, inside this process, and
        return its result once it finishes.

        Pass the function's arguments positionally, then any options as
        keywords. The function can be sync or async. It gets no context and
        can't make ``ctx`` calls. It runs on a thread of the attempt's own,
        not on the flow's event loop. An async function runs there on an
        event loop shared by the attempt's async steps, so a loop-bound
        client can be reused across them. Any task it starts but doesn't
        await is cancelled when it returns.

        Args:
            name: The step's name.
            fn: The function to run.
            *args: Positional inputs for the function.
            retry: Retries in-process. Defaults to a single attempt.

        Returns:
            The function's return value.
        """
        ...

    async def sleep(self, duration: timedelta | str) -> None:
        """
        Sleep for the duration, as a step, and return once the sleep is over.

        If the sleep is still running, the attempt may suspend here, and the
        flow replays from the start once the sleep is over. The wake time is
        fixed when the sleep starts, so a replay doesn't restart it.

        Args:
            duration: How long to sleep, from 5 seconds to 30 days: a ``timedelta``,
                rounded up to whole milliseconds, or a whole number and one
                unit (ms, s, m, h or d), such as ``"30s"``, ``"90m"`` or
                ``"2d"``.

        Raises:
            TypeError: ``duration`` isn't a ``timedelta`` or a string.
            ValueError: A string that isn't a whole number and one unit, a
                negative ``timedelta``, or a duration shorter than 5 seconds
                or longer than 30 days.
        """
        ...

    async def wait_for_signal(self, channel_name: str) -> Any:
        """
        Waits for a signal sent to this workflow run, and returns its payload.

        A sender signals the run with
        ``render workflows signals send <flowRunId> <channelName>`` or
        ``POST /flow-runs/{flowRunId}/signals/{channelName}``, using the same
        ``channel_name``. A signal sent with no payload returns ``None``.
        Each wait on a channel gets the first signal sent on it, even one sent
        before the wait, so waiting on the same channel again returns the same
        signal. The wait has no deadline and can stop this attempt and resume
        the flow in a new one.

        Raises:
            TypeError: ``channel_name`` isn't a string.
            ValueError: ``channel_name`` isn't 1 to 128 letters, digits,
                spaces, ``.``, ``_`` or ``-``.
        """
        ...


class WorkflowTaskContext(TaskContext):
    """The TaskContext handed to tasks by the workflow runtime."""

    def __init__(
        self, client: UDSClient, input_response: InputResponse | None = None
    ) -> None:
        self._client = client
        self._metadata = TaskRunMetadata(
            task_run_id=(
                input_response.task_run_id
                if input_response and not isinstance(input_response.task_run_id, Unset)
                else None
            ),
            root_task_run_id=(
                input_response.root_task_run_id or None
                if input_response
                and not isinstance(input_response.root_task_run_id, Unset)
                else None
            ),
            parent_task_run_id=(
                input_response.parent_task_run_id
                if input_response
                and not isinstance(input_response.parent_task_run_id, Unset)
                else None
            ),
        )

    @property
    def metadata(self) -> TaskRunMetadata:
        return self._metadata

    async def run(
        self, task: TaskDefinition[P, R], *args: P.args, **kwargs: P.kwargs
    ) -> R:
        # Imported here because render.workflows.flow imports this module.
        from render.workflows.flow import FlowDefinition

        if isinstance(task, FlowDefinition):
            raise TypeError(f"ctx.run({task.name}): a task can't start a flow")
        return await self._client.run_subtask(
            task.name, _encode_input(task.name, args, kwargs)
        )


def _encode_input(
    task_name: str, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> list[Any] | dict[str, Any]:
    """
    Shape call arguments into the wire format.

    Positional arguments travel as a list, named parameters as a dict; the two
    cannot be mixed because the receiving end has no way to merge them.
    """
    if args and kwargs:
        raise ValueError(
            f"Cannot mix positional and keyword arguments when calling "
            f"'{task_name}'. Use either positional arguments "
            f"(e.g., ctx.run(task, arg1, arg2)) or keyword arguments "
            f"(e.g., ctx.run(task, param1=value1)), but not both."
        )

    if kwargs:
        return dict(kwargs)
    return list(args)
