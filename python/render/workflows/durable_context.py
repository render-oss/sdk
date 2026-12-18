"""The FlowContext the workflow runtime hands to flows."""

from __future__ import annotations

import asyncio
import inspect
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, TypeVar, cast

from render.client.errors import (
    DeterminismError,
    ExecutionError,
    FlowNestedStepError,
    FlowUnreachableError,
    RenderError,
    StepError,
    TerminalFlowError,
)
from render.workflows import _determinism
from render.workflows._models.history import History
from render.workflows._models.step import StepKey, StepRecord, StepResult, StepType
from render.workflows._models.task import DeterminismDetails, DeterminismKind
from render.workflows._models.wait import FinishedStep
from render.workflows._models.wire import UNSET, Unset
from render.workflows._step_loop import _StepLoop
from render.workflows._utils import clock, serializers
from render.workflows._utils.duration import sleep_ms
from render.workflows._utils.step_errors import (
    raised_error,
    recorded_error,
)
from render.workflows._utils.step_journal import (
    FlowSuspended,
    RunFailure,
    StepJournal,
)
from render.workflows.context import FlowContext, FlowRunMetadata
from render.workflows.flow import FlowDefinition
from render.workflows.step_future import StepFuture, StepFutureOutcome
from render.workflows.task import Retry, TaskDefinition

if TYPE_CHECKING:
    from types import TracebackType

    from render.workflows._models.task import InputResponse
    from render.workflows.client import UDSClient


T = TypeVar("T")

# The channel names renderd and the REST signal call accept.
_SIGNAL_CHANNEL_RE = re.compile(r"[A-Za-z0-9 ._-]{1,128}")


class _ConcurrentStepError(TerminalFlowError):
    """A ctx call made while another step is open."""


def _one_call_at_a_time(open_step: StepContext) -> str:
    return (
        f"A flow runs one ctx call at a time: await each ctx call before making "
        f"the next one. Step {open_step.step_key.seq} ({open_step.name!r}) is "
        f"still open. asyncio.gather, asyncio.TaskGroup and create_task over "
        f"ctx calls aren't currently supported."
    )


@dataclass(frozen=True)
class StepContext:
    """One step of a flow attempt, keyed by the order it started."""

    step_key: StepKey
    name: str
    retry: Retry | None
    attempt: int = 0
    """The attempt the step is on, counting from 0."""


_step_context_var: ContextVar[StepContext | None] = ContextVar(
    "step_context", default=None
)


def _current_step_context() -> StepContext | None:
    """The step running now, or None outside a step.

    Internal until the shape of step context settles. Threads the step starts
    don't inherit it. To read it in one, run the thread's work with
    contextvars.copy_context().run.
    """
    return _step_context_var.get()


def _advance_attempt(step_ctx: StepContext) -> StepContext:
    """The step moves to its next attempt, which becomes the current step."""
    step_ctx = replace(step_ctx, attempt=step_ctx.attempt + 1)
    _step_context_var.set(step_ctx)
    return step_ctx


class DurableFlowContext(FlowContext):
    """The FlowContext handed to flows by the workflow runtime."""

    _metadata: FlowRunMetadata
    _failure: RunFailure
    _journal: StepJournal
    _next_seq: int = 0
    """The seq the next step will take."""
    _open_step: StepContext | None = None
    """The step that owns the one-call-at-a-time slot, from sequence
    allocation until the step returns or raises."""
    _entered: bool = False
    """Whether the context has run its attempt. A context runs one attempt."""
    _cancelled: bool = False
    _next_batch: int
    """Batch number for the next live /wait. Starts past the highest batch
    recorded in history, so stamped batch numbers keep rising across the
    run's attempts."""
    _recorded_batches: deque[tuple[int, tuple[StepKey, ...]]]
    """Recorded /wait batches that replay hasn't served yet. Holds keys only,
    so truncating history still frees the steps' payloads."""
    _held: dict[StepKey, tuple[StepFuture[Any], StepRecord]]
    """Called steps whose recorded batch replay hasn't served yet, with the
    future each one settles."""

    def __init__(self, client: UDSClient, input_response: InputResponse) -> None:
        task_run_id = input_response.task_run_id
        if isinstance(task_run_id, Unset) or not task_run_id:
            raise RenderError("flow input is missing its task_run_id")
        if input_response.inline_retry_mode not in (UNSET, "local"):
            raise RenderError(
                f"inline retry mode {input_response.inline_retry_mode!r} "
                f"isn't supported. Steps retry locally"
            )
        # Steps compress their payloads, and whether this Python can never
        # changes, so fail here, before the flow runs anything.
        serializers.require_zstd()
        self._metadata = FlowRunMetadata(
            flow_run_id=task_run_id,
            # A top-level flow is its own root, and has no parent.
            root_flow_run_id=_optional_id(input_response.root_task_run_id)
            or task_run_id,
            parent_flow_run_id=_optional_id(input_response.parent_task_run_id),
        )
        self._workflow_attempt = (
            0 if isinstance(input_response.attempt, Unset) else input_response.attempt
        )
        self._failure = RunFailure()
        history = _replay_history(input_response)
        self._recorded_batches = _completion_batches(history)
        self._next_batch = (
            self._recorded_batches[-1][0] + 1 if self._recorded_batches else 1
        )
        self._held = {}
        self._journal = StepJournal(
            client,
            history,
            session_id=task_run_id,
            failure=self._failure,
        )
        self._step_loop = _StepLoop()

    def __enter__(self) -> DurableFlowContext:
        # A reused context would replay from its last seq, and could carry a
        # stale run failure into the next attempt.
        if self._entered:
            raise RuntimeError("a DurableFlowContext runs one flow attempt")
        self._entered = True
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        unawaited = self._open_step
        self._open_step = None
        self._step_loop.close()
        # Only an invoke holds the slot past its call, until it is awaited.
        if unawaited is not None and exc_type is None:
            self._failure.stop(
                TerminalFlowError(
                    f"The flow returned before awaiting step "
                    f"{unawaited.step_key.seq} ({unawaited.name!r}). Await "
                    f"each ctx call, such as await ctx.invoke(...)."
                )
            )
        # A run failure or a suspension stops the run even if the flow caught
        # it, returned normally, or raised a different error in its place.
        self._failure.raise_if_set()
        # A failed flow can stop short of its history; a successful one
        # can't. E.g. a replay that returns before a recorded refund step.
        if exc_type is None:
            self._validate_completion()

    @property
    def metadata(self) -> FlowRunMetadata:
        return self._metadata

    @property
    def run_failure(self) -> ExecutionError | FlowSuspended | None:
        """What stopped the attempt, or None if nothing did."""
        return self._failure.error

    def _cancel_steps(self) -> None:
        """Stop the attempt: cancel the async step running now, if any, and
        fail the flow's next ctx call or step attempt with CancelledError.
        Safe to call from any thread."""
        self._cancelled = True
        self._step_loop.cancel()

    def _raise_if_cancelled(self) -> None:
        # A BaseException, so `except Exception` in the flow doesn't catch it
        # and no step records it.
        if self._cancelled:
            raise asyncio.CancelledError()

    def _validate_completion(self) -> None:
        """A successful flow must have consumed every recorded step."""
        recorded = self._journal.unconsumed_step(self._next_seq)
        if recorded is None:
            return
        # A signal step's name is its channel.
        name = (
            recorded.signal_channel
            if recorded.type_ is StepType.SIGNAL
            else recorded.task_name
        )
        raise self._failure.stop(
            DeterminismError(
                DeterminismDetails(
                    step_key=recorded.step_key,
                    kind=DeterminismKind.TYPE,
                    workflow_attempt=recorded.workflow_attempt,
                    expected=f"{recorded.type_.value} step {name or ''}",
                    actual="flow completion before the recorded step",
                )
            )
        )

    def invoke(self, task: Any, *args: Any, **kwargs: Any) -> Awaitable[Any]:
        # A flow target runs as a child flow run, through the same invoked
        # step as a task.
        if not isinstance(task, (TaskDefinition, FlowDefinition)):
            raise TypeError(
                "ctx.invoke takes a registered task or flow. Use ctx.step to run "
                "a function"
            )
        if kwargs:
            # Steps record their input as an argument list, so keyword
            # inputs would need their own replay check.
            raise TypeError(
                f"ctx.invoke({task.name}) got keyword arguments {sorted(kwargs)}. "
                f"Pass the task's arguments positionally"
            )
        try:
            encoded_args = serializers.encode(list(args))
        except (TypeError, ValueError) as e:
            # Nothing is recorded: a run with these arguments can't replay.
            raise self._failure.stop(
                TerminalFlowError(
                    f"ctx.invoke({task.name}): arguments can't be encoded: {e}"
                )
            ) from None
        # Starts the task now, so the task runs even if the flow awaits
        # the result later.
        future = self._start_invoke(task.name, encoded_args)
        return self._wait_for(future)

    def _start_invoke(self, task_name: str, encoded_args: str) -> StepFuture[Any]:
        """Start the task, or settle it from its record on a replay. The
        invoke keeps the one-call-at-a-time slot until _wait_for settles it."""
        with self.start_step(task_name, None, release=False) as (
            step_ctx,
            recorded_step,
        ):
            future: StepFuture[Any] = StepFuture(
                step_ctx.step_key, StepType.INVOKED, task_name
            )
            if recorded_step is None:
                self._journal.invoke(step_ctx, encoded_args)
                return future
            divergence = _determinism.args_divergence(
                recorded_step, task_name, encoded_args, StepType.INVOKED
            )
            if divergence is not None:
                raise self._failure.stop(DeterminismError(divergence))
            # An open step already started its task, so a replay waits on it
            # by its step key and starts nothing.
            if recorded_step.completed_at is not None:
                self._settle_or_hold(future, recorded_step)
            return future

    async def sleep(self, duration: timedelta | str) -> None:
        future = self._start_sleep(sleep_ms(duration))
        await self._wait_for(future)

    def _start_sleep(self, duration_ms: int) -> StepFuture[None]:
        """Start the sleep, or settle it from its record on a replay. The
        sleep keeps the one-call-at-a-time slot until _wait_for settles it."""
        with self.start_step("sleep", None, release=False) as (
            step_ctx,
            recorded_step,
        ):
            future: StepFuture[None] = StepFuture(
                step_ctx.step_key, StepType.SLEEP, f"sleep({duration_ms}ms)"
            )
            if recorded_step is not None:
                divergence = _determinism.sleep_divergence(recorded_step, duration_ms)
                if divergence is not None:
                    raise self._failure.stop(DeterminismError(divergence))
                if recorded_step.completed_at is not None:
                    self._settle_or_hold(future, recorded_step)
                    return future
            # The sleep finishes only through /wait.
            self._journal.sleep(step_ctx, duration_ms)
            return future

    async def wait_for_signal(self, channel_name: str) -> Any:
        if not isinstance(channel_name, str):
            raise TypeError(
                f"ctx.wait_for_signal takes a channel_name string, "
                f"got {type(channel_name).__name__}"
            )
        if not _SIGNAL_CHANNEL_RE.fullmatch(channel_name):
            raise ValueError(
                "ctx.wait_for_signal needs a channel_name of 1 to 128 letters, "
                "digits, spaces, '.', '_' or '-'"
            )
        future = self._start_signal(channel_name)
        return await self._wait_for(future)

    def _start_signal(self, channel_name: str) -> StepFuture[Any]:
        """Start the signal step, or settle it from its record on a replay.
        The signal keeps the one-call-at-a-time slot until _wait_for settles
        it."""
        with self.start_step(channel_name, None, release=False) as (
            step_ctx,
            recorded_step,
        ):
            future: StepFuture[Any] = StepFuture(
                step_ctx.step_key, StepType.SIGNAL, channel_name
            )
            if recorded_step is None:
                self._journal.signal(step_ctx, channel_name)
                return future
            divergence = _determinism.signal_divergence(recorded_step, channel_name)
            if divergence is not None:
                raise self._failure.stop(DeterminismError(divergence))
            # Like an invoke: an open signal step is already registered, so a
            # replay only waits on it by its step key.
            if recorded_step.completed_at is not None:
                self._settle_or_hold(future, recorded_step)
            return future

    def _settle_or_hold(
        self, future: StepFuture[Any], recorded_step: StepRecord
    ) -> None:
        """Defer a step a /wait completed until its batch is served, so replay
        settles steps in the order the first run did."""
        if recorded_step.completion_batch is None:
            future._settle(self._outcome(future, recorded_step))
        else:
            self._held[future._step_key] = (future, recorded_step)

    async def _wait_for(self, future: StepFuture[T]) -> T:
        """Wait until the future's step finishes and return or raise its
        outcome, or stop the attempt when renderd suspends it. Releases the
        one-call-at-a-time slot either way. One /wait is enough: a "proceed"
        answer finishes at least one target, and the future's step is the only
        target. _settled raises if it didn't."""
        try:
            # Lets the flow's other tasks run while this call holds the
            # slot, the same as ctx.step does.
            await asyncio.sleep(0)
            while not future.done() and self._recorded_batches:
                self._serve_recorded_batch(future)
            if not future.done():
                # Sent from the step thread, so the flow's loop stays free
                # while renderd holds the request open.
                result = await self._step_loop.call(
                    self._journal.wait, [future._step_key], self._next_batch
                )
                if result.action == "suspending":
                    raise self._failure.stop(FlowSuspended())
                self._next_batch += 1
                for finished in result.finished:
                    if finished.step_key.seq == future._step_key.seq:
                        future._settle(self._outcome(future, finished))
            outcome = future._settled()
            if outcome.error is not None:
                # Built here, like a replayed step's error, so it carries
                # this attempt's run and step.
                raise raised_error(
                    future._label,
                    outcome.error,
                    session_id=self._metadata.flow_run_id,
                    step_key=future._step_key,
                )
            # A step that didn't fail has its value, None for a sleep.
            return cast("T", outcome.value)
        finally:
            # sleep, signal and invoke start their step with release=False, so the
            # slot stays held while the step is open in renderd. This is
            # where the step settles, so it's where the slot comes back. That
            # stops a second ctx call from starting while one is still open.
            if (
                self._open_step is not None
                and self._open_step.step_key == future._step_key
            ):
                self._open_step = None

    def _serve_recorded_batch(self, future: StepFuture[Any]) -> None:
        """Settle every step the lowest recorded batch completed. Each must
        be a step this replay has called and is holding, or replay has
        diverged from the run that recorded the batch."""
        batch, step_keys = self._recorded_batches.popleft()
        for key in step_keys:
            if key not in self._held:
                completed = ", ".join(str(k.seq) for k in step_keys)
                raise self._failure.stop(
                    DeterminismError(
                        DeterminismDetails(
                            step_key=key,
                            kind=DeterminismKind.TYPE,
                            expected=f"a wait on step {completed}, which "
                            f"wait batch {batch} completed",
                            actual=f"a wait on step {future._step_key.seq} "
                            f"({future._label}) before step {key.seq} was "
                            f"called",
                        )
                    )
                )
        for key in step_keys:
            held_future, recorded_step = self._held.pop(key)
            held_future._settle(self._outcome(held_future, recorded_step))

    def _outcome(
        self, future: StepFuture[Any], finished: StepRecord | FinishedStep
    ) -> StepFutureOutcome[Any]:
        """A finished step's outcome, as step history records it. Keeps the
        wire error, like a replayed step's record does."""
        if finished.error is not None:
            return StepFutureOutcome(error=finished.error)
        match future._kind:
            case StepType.INVOKED:
                call = "invoke"
            case StepType.SIGNAL:
                # A signal's payload is encoded like a task result.
                call = "wait_for_signal"
            case StepType.SLEEP:
                # A sleep has no output.
                return StepFutureOutcome()
            case _:
                # An SDK bug: only invoke, sleep and signal wait through a
                # StepFuture.
                raise self._failure.stop(
                    TerminalFlowError(
                        f"step {future._step_key.seq} has unhandled kind "
                        f"{future._kind.value!r}"
                    )
                )
        try:
            return StepFutureOutcome(value=_child_output(finished.output))
        except RenderError as e:
            # A broken result contract, not the task's failure: the flow
            # can't catch it, and a retry would replay the same output.
            raise self._failure.stop(
                TerminalFlowError(f"ctx.{call}({future._label}): {e}")
            ) from e

    async def step(self, name: Any, fn: Any, /, *args: Any, **kwargs: Any) -> Any:
        if not isinstance(name, str):
            raise TypeError(
                "ctx.step takes the step's name first, such as "
                'ctx.step("charge", charge, order_id)'
            )
        if not name:
            raise ValueError("ctx.step needs a non-empty step name")
        if isinstance(fn, FlowDefinition):
            raise TypeError(
                f"ctx.step({fn.name}): {fn.name} is a flow. "
                f"Use ctx.invoke to run it as a child flow"
            )
        if isinstance(fn, TaskDefinition):
            raise TypeError(
                f"ctx.step({fn.name}): {fn.name} is a registered task. "
                f"Use ctx.invoke to run it"
            )
        if not callable(fn):
            raise TypeError("ctx.step takes a function to run as a step")

        retry = _step_retry(kwargs)
        with self.start_step(name, retry) as (step_ctx, recorded_step):
            # Lets the flow's other tasks run while this call holds the slot,
            # so a call they make overlaps it and fails the run. Without it,
            # Python 3.14 can finish a fast step before they get a turn.
            await asyncio.sleep(0)
            # The flow resumes once the step settles.
            return await self._step_loop.call(
                self._settled_step, step_ctx, recorded_step, fn, args
            )

    def _settled_step(
        self,
        step_ctx: StepContext,
        recorded_step: StepRecord | None,
        fn: Callable[..., Any],
        args: tuple[Any, ...],
    ) -> Any:
        """Run the step to its recorded outcome, and return or raise it."""
        try:
            return self._run_step(step_ctx, recorded_step, fn, args)
        except ExecutionError as error:
            if not isinstance(error, StepError):
                # Runtime failures stop this attempt and go to the executor.
                # Recovery may supersede it before its callback is accepted;
                # they are not persisted as application step outcomes.
                self._failure.stop(error)
            self._failure.raise_if_set()

            completion = error.to_step_completion()
            outcome = (
                self._journal.finish_attempt(completion)
                if completion is not None
                else None
            )

            # A recoverable failure reaches flow code only after its write.
            self._failure.raise_if_set()
            if outcome is None:
                raise
        return self._recorded_outcome(step_ctx, outcome)

    @contextmanager
    def start_step(
        self, name: str, retry: Retry | None, *, release: bool = True
    ) -> Generator[tuple[StepContext, StepRecord | None], None, None]:
        """
        Number a step as it starts and hold the one-call-at-a-time slot until
        it finishes. ctx calls run one at a time, so the numbering follows
        the order the flow calls them. Yields the step, at the attempt a
        replay picks up from, with its record if it has one. Fails the run
        first if the call can't start a step: see _guard_step. With release
        False, a step that starts without error keeps the slot, and the
        caller releases it once the step settles.
        """
        self._guard_step()
        # A negative policy retries nothing, the same as 0.
        if retry is not None and retry.max_retries < 0:
            retry = replace(retry, max_retries=0)
        step_key = StepKey(seq=self._next_seq)
        recorded_step, attempt = self._journal.step_state(step_key)
        step_ctx = StepContext(
            step_key=step_key, name=name, retry=retry, attempt=attempt
        )

        self._next_seq += 1
        self._open_step = step_ctx
        token = _step_context_var.set(step_ctx)
        started = False
        try:
            yield step_ctx, recorded_step
            started = True
        finally:
            # Restores the value from before the step, past any attempt's set.
            _step_context_var.reset(token)
            # A step that failed to start, e.g. a write that didn't go
            # through or a divergence, never gets a future to wait on, so
            # nothing else would give the slot back.
            if release or not started:
                self._open_step = None

    def _guard_step(self) -> None:
        """Stop a ctx call that can't start a step: one made from inside a
        step, one made while another is open, or one after the attempt
        stopped. start_step runs it, so no ctx call can skip it."""
        self._raise_if_cancelled()
        self._failure.raise_if_set()
        # Either fails the run, even if the flow or an enclosing step
        # catches it.
        outer_step = _current_step_context()
        if outer_step is not None:
            raise self._failure.stop(
                FlowNestedStepError(
                    f"ctx methods can't be called within a step: step "
                    f"{outer_step.name!r} made a ctx call from its function. "
                    f"Make ctx calls from the flow function instead."
                )
            )
        if self._open_step is not None:
            raise self._failure.stop(
                _ConcurrentStepError(_one_call_at_a_time(self._open_step))
            )

    def _run_step(
        self,
        step_ctx: StepContext,
        recorded_step: StepRecord | None,
        fn: Callable[..., Any],
        args: tuple[Any, ...],
    ) -> Any:
        encoded_args = self._checked_args(step_ctx, recorded_step, args)

        # A finished step returns its recorded outcome instead of running again.
        if recorded_step is not None and recorded_step.completed_at is not None:
            if recorded_step.error is not None:
                raise raised_error(
                    step_ctx.name,
                    recorded_step.error,
                    session_id=self._metadata.flow_run_id,
                    step_key=step_ctx.step_key,
                )
            return _decoded_output(recorded_step)

        if recorded_step is None:
            self._journal.start(step_ctx, encoded_args)

        # Failed argument encoding raised above unless this was a replay.
        if encoded_args is None:
            raise TerminalFlowError("step input is missing after argument validation")

        max_retries = step_ctx.retry.max_retries if step_ctx.retry else 0
        if step_ctx.attempt > max_retries:
            if recorded_step is None:
                raise TerminalFlowError(
                    f"ctx.step({step_ctx.name}) has no recorded start"
                )
            outcome = self._fail_resumed_past_retries(
                step_ctx, max_retries, recorded_step.started_at
            )
            return self._recorded_outcome(step_ctx, outcome)

        output = self._run_attempts(step_ctx, fn, encoded_args)
        outcome = self._journal.complete(step_ctx, output)
        if outcome is not None:
            return self._recorded_outcome(step_ctx, outcome)
        # Return the decoded output, so a first run sees what a replay would.
        return serializers.decode(output)

    def _recorded_outcome(self, step_ctx: StepContext, outcome: StepResult) -> Any:
        """Return or raise the outcome another worker recorded first."""
        if outcome.error is not None:
            raise raised_error(
                step_ctx.name,
                outcome.error,
                session_id=self._metadata.flow_run_id,
                step_key=step_ctx.step_key,
            )
        return serializers.decode(outcome.output) if outcome.output else None

    def _checked_args(
        self,
        step_ctx: StepContext,
        recorded_step: StepRecord | None,
        args: tuple[Any, ...],
    ) -> str | None:
        """Encode and check args; a replayed encoding failure has no input."""
        try:
            return _encode_and_check_args(step_ctx, recorded_step, args)
        except (TypeError, ValueError) as e:
            # A completed encoding failure is raised from its recorded outcome.
            if recorded_step is not None and recorded_step.completed_at is not None:
                return None
            # A new step records its failed input encoding without an input.
            # An open one was cut off before recording that failure.
            started_at = (
                self._journal.start(step_ctx) if recorded_step is None else clock.now()
            )
            raise self._step_failure(
                step_ctx,
                e,
                started_at=started_at,
            ) from None

    def _run_attempts(
        self,
        step_ctx: StepContext,
        fn: Callable[..., Any],
        encoded_args: str,
    ) -> str:
        """Run the step until it succeeds or runs out of retries.

        Returns the encoded result, which is not yet recorded.

        Raises:
            StepError: The final attempt failed. It carries the failed attempt,
                not yet recorded.
        """
        retry = step_ctx.retry
        max_retries = retry.max_retries if retry else 0

        while True:
            self._raise_if_cancelled()
            started_at = clock.now()
            try:
                # Each attempt decodes fresh arguments, so mutations from a
                # failed call cannot affect the next attempt or a replay.
                # Decoding is the copy, and is cheaper than copy.deepcopy.
                result = fn(*_decoded_args(encoded_args))
                if inspect.isawaitable(result):
                    result = self._step_loop.run(result, step_ctx.name)
            except (TerminalFlowError, FlowUnreachableError):
                raise
            except Exception as e:
                # A runtime guard may have been caught and wrapped by user code.
                self._failure.raise_if_set()
                if not retry or step_ctx.attempt >= max_retries:
                    raise self._step_failure(
                        step_ctx, e, started_at=started_at
                    ) from None

                ended_at = clock.now()
                retry_at = _retry_at(retry, step_ctx.attempt, ended_at)
                self._journal.attempt_failed(
                    step_ctx,
                    recorded_error(e),
                    started_at=started_at,
                    ended_at=ended_at,
                    retry_at=retry_at,
                )
                # Back off here, at the failure, so a resumed attempt never waits.
                time.sleep(_seconds_until(retry_at, clock.now()))
                step_ctx = _advance_attempt(step_ctx)
                continue

            # A swallowed runtime violation still stops this attempt.
            self._failure.raise_if_set()

            try:
                return serializers.encode(result)
            except (TypeError, ValueError) as e:
                # Not retried: another attempt would repeat the function's
                # side effects and return a result that still can't be encoded.
                raise self._step_failure(
                    step_ctx,
                    e,
                    started_at=started_at,
                ) from None

    def _fail_resumed_past_retries(
        self, step_ctx: StepContext, max_retries: int, started_at: datetime
    ) -> StepResult:
        """Fail a step resumed past its retries without running it again.

        Returns the outcome another worker recorded first, if this failure's
        write lost.

        Raises:
            StepError: The step's last recorded failed attempt, not yet
                recorded as its outcome.
            TerminalFlowError: No attempt was recorded, and this failure was.
        """
        prev_attempts = self._journal.attempts(step_ctx.step_key)
        if prev_attempts:
            final = prev_attempts[-1]
            raise raised_error(
                step_ctx.name,
                final.error,
                session_id=self._metadata.flow_run_id,
                step_key=step_ctx.step_key,
                completion=final,
            )

        message = (
            f"ctx.step({step_ctx.name}) resumed at attempt {step_ctx.attempt}, "
            f"past its {max_retries} retries"
        )
        outcome = self._journal.finish_attempt(
            self._journal.create_failed_attempt(
                replace(step_ctx, attempt=step_ctx.attempt - 1),
                recorded_error(TerminalFlowError(message)),
                started_at=started_at,
                workflow_attempt=self._workflow_attempt,
            )
        )
        if outcome is not None:
            return outcome
        raise TerminalFlowError(message)

    def _step_failure(
        self,
        step_ctx: StepContext,
        error: Exception,
        *,
        started_at: datetime,
    ) -> StepError:
        recorded = recorded_error(error)
        return raised_error(
            step_ctx.name,
            recorded,
            session_id=self._metadata.flow_run_id,
            step_key=step_ctx.step_key,
            completion=self._journal.create_failed_attempt(
                step_ctx,
                recorded,
                started_at=started_at,
                workflow_attempt=self._workflow_attempt,
            ),
        )


def _replay_history(input_response: InputResponse) -> History:
    input_response.history.validate()
    return input_response.history


def _completion_batches(
    history: History,
) -> deque[tuple[int, tuple[StepKey, ...]]]:
    by_batch: dict[int, list[StepKey]] = {}
    for step in history.steps:
        if step.completed_at is not None and step.completion_batch is not None:
            by_batch.setdefault(step.completion_batch, []).append(step.step_key)
    return deque((batch, tuple(by_batch[batch])) for batch in sorted(by_batch))


def _step_retry(kwargs: dict[str, Any]) -> Retry | None:
    """The step's retry policy, from ctx.step's keyword arguments."""
    retry = kwargs.pop("retry", None)
    if kwargs:
        raise TypeError(
            f"ctx.step got unexpected keyword arguments {sorted(kwargs)}. "
            f"Pass the function's arguments positionally, or bind them "
            f"with functools.partial"
        )
    return retry


def _encode_and_check_args(
    step_ctx: StepContext,
    recorded_step: StepRecord | None,
    args: tuple[Any, ...],
) -> str:
    """
    The step's args, encoded and, on a replay, checked against its record.

    Raises DeterminismError if a replay diverges from its record, or the
    encoding error if the args can't be encoded.
    """
    # A replay is checked before the step can run or record anything.
    try:
        encoded_args = serializers.encode(list(args))
    except (TypeError, ValueError):
        if recorded_step is not None:
            divergence = _determinism.encoding_failure_divergence(
                recorded_step, step_ctx.name
            )
            if divergence is not None:
                raise DeterminismError(divergence) from None
        raise

    if recorded_step is not None:
        # Confirm it matches what we previously saw
        divergence = _determinism.args_divergence(
            recorded_step, step_ctx.name, encoded_args
        )
        if divergence is not None:
            raise DeterminismError(divergence)
    return encoded_args


def _decoded_output(recorded_step: StepRecord) -> Any:
    """A finished step's recorded output."""
    output = recorded_step.output
    return serializers.decode(output) if output else None


def _optional_id(run_id: str | Unset) -> str | None:
    return None if isinstance(run_id, Unset) or not run_id else run_id


def _child_output(output: str | None) -> Any:
    if not output:
        return None
    return serializers.task_result(serializers.decode(output))


def _decoded_args(encoded: str) -> list[Any]:
    return cast("list[Any]", serializers.decode(encoded))


def _retry_delay_ms(retry: Retry, failed_attempt: int) -> int:
    """The scheduler delay after this failed attempt."""
    return max(
        0,
        int(retry.wait_duration_ms * retry.backoff_scaling**failed_attempt),
    )


def _retry_at(retry: Retry, failed_attempt: int, failed_at: datetime) -> datetime:
    """When the attempt after this failed one starts."""
    return failed_at + timedelta(milliseconds=_retry_delay_ms(retry, failed_attempt))


def _seconds_until(deadline: datetime, now: datetime) -> float:
    """The seconds from now until the deadline, or 0 once it has passed."""
    return max(0.0, (deadline - now).total_seconds())
