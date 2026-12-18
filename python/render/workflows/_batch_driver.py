"""The driver that runs a flow attempt's loop and settles its ctx calls."""

from __future__ import annotations

import asyncio
import logging
import queue
from collections import deque
from collections.abc import Callable, Coroutine
from typing import Any, TypeVar

from render.client.errors import (
    DeterminismError,
    ExecutionError,
    RenderError,
    TerminalFlowError,
)
from render.workflows._flow_loop import _FlowLoop
from render.workflows._models.history import History
from render.workflows._models.step import StepKey, StepRecord, StepType
from render.workflows._models.task import DeterminismDetails, DeterminismKind
from render.workflows._models.wait import FinishedStep
from render.workflows._step_loop import _StepLoop
from render.workflows._utils import serializers
from render.workflows._utils.step_journal import (
    FlowSuspended,
    RunFailure,
    StepJournal,
)
from render.workflows.step_future import StepFuture, StepFutureOutcome

T = TypeVar("T")

logger = logging.getLogger(__name__)

_NOT_A_CTX_CALL = (
    "The workflow is waiting on something other than a ctx call, such as a "
    "timer or a request made outside a step. Await only ctx calls in workflow "
    "code."
)

_BUSY_TURNS_BEFORE_WAIT = 1000
"""Turns a flow may keep yielding while it awaits a sleep or invoke before the
driver sends /wait anyway, as if the flow had blocked. A few milliseconds."""


def _run_bounded(loop: _FlowLoop) -> None:
    """Run the loop until it blocks, or for _BUSY_TURNS_BEFORE_WAIT turns, so
    a task that swallows its cancel and keeps yielding is left behind instead
    of hanging the attempt's teardown."""
    for _ in range(_BUSY_TURNS_BEFORE_WAIT):
        if not loop.run_once():
            return


_StepResult = tuple[int, "BaseException | None", Any]
"""An inline step's seq and how it ended: the error it raised, or None and
its value."""


class _BatchDriver:
    """
    Runs a flow attempt on its flow loop and settles the ctx calls the flow
    awaits, one batch each time the flow blocks. The order is a port of
    TypeScript's settleNextBatch.

    DurableFlowContext owns the ctx API and step history; this owns what the
    flow is waiting on and when it resumes.
    """

    _cancelled: bool = False
    _next_batch: int
    """Batch number for the next live /wait. Starts past the highest batch
    recorded in history, so stamped batch numbers keep rising across the
    run's attempts."""
    _recorded_batches: deque[tuple[int, tuple[StepKey, ...]]]
    """Recorded /wait batches that replay hasn't served yet. Holds keys only,
    so truncating history still frees the steps' payloads."""
    _held: dict[StepKey, tuple[StepFuture[Any], StepRecord]]
    """Called steps whose recorded batch replay hasn't served yet."""
    _waiting: dict[StepKey, tuple[StepFuture[Any], asyncio.Future[None]]]
    """Sleeps, invokes and signals the flow awaits that haven't settled. They
    are the next /wait's targets."""
    _running: dict[int, asyncio.Future[Any]]
    """Inline steps running off the flow thread, by seq."""
    _step_results: queue.Queue[_StepResult | None]
    """None wakes the driver to stop the attempt. Only the driver reads it."""
    _tearing_down: bool = False

    def __init__(
        self,
        journal: StepJournal,
        failure: RunFailure,
        history: History,
        step_loop: _StepLoop,
    ) -> None:
        self._journal = journal
        self._failure = failure
        self._step_loop = step_loop
        self._recorded_batches = _completion_batches(history)
        self._next_batch = (
            self._recorded_batches[-1][0] + 1 if self._recorded_batches else 1
        )
        self._held = {}
        self._waiting = {}
        self._running = {}
        self._step_results = queue.Queue()

    @property
    def stopping(self) -> bool:
        """Whether the attempt is cancelled or tearing down, so a new ctx
        call raises CancelledError."""
        return self._cancelled or self._tearing_down

    def cancel(self) -> None:
        """Stop the attempt. Safe to call from any thread."""
        self._cancelled = True
        self._step_loop.cancel()
        # A driver inside /wait sees the flag once renderd answers.
        self._step_results.put(None)

    def first_unserved_batch(self) -> tuple[int, tuple[StepKey, ...]] | None:
        return self._recorded_batches[0] if self._recorded_batches else None

    async def await_settled(self, future: StepFuture[Any]) -> None:
        """Wait until the driver settles the future at a block point."""
        if future.done():
            return
        key = future._step_key
        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiting[key] = (future, waiter)
        try:
            await waiter
        finally:
            self._waiting.pop(key, None)

    async def run_inline(self, seq: int, work: Callable[[], Any]) -> Any:
        """Returns or raises the step's outcome at a block point, not when its
        work finishes."""
        results = self._step_results

        def run() -> None:
            try:
                value = work()
            except BaseException as error:
                results.put((seq, error, None))
            else:
                results.put((seq, None, value))

        waiter: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._step_loop.submit(run)
        self._running[seq] = waiter
        try:
            return await waiter
        finally:
            self._running.pop(seq, None)

    def run(self, flow: Coroutine[Any, Any, T]) -> T:
        """Run the flow attempt on a flow loop, on the calling thread, and
        return or raise its outcome. A run failure wins over the flow's own
        outcome, even if flow code caught it."""
        loop = _FlowLoop(self._failure)
        main = loop.create_task(flow)
        busy_turns = 0
        try:
            while True:
                busy = loop.run_once()
                if self._failure.error is not None or self._cancelled:
                    break
                # A flow that returns with an inline step running waits for
                # it, so its outcome is recorded. Its other tasks run until
                # they block, so one partway into a ctx.step starts it. Tasks
                # still yielding after _BUSY_TURNS_BEFORE_WAIT turns are torn
                # down.
                if (
                    main.done()
                    and not self._running
                    and (not busy or busy_turns >= _BUSY_TURNS_BEFORE_WAIT)
                ):
                    break
                if not busy:
                    busy_turns = 0
                    if not self._settle_next_batch():
                        break
                    continue
                # The flow keeps yielding, such as while it polls a task with
                # asyncio.sleep(0). Hand it whatever settles without
                # blocking.
                if self._settle_without_blocking():
                    busy_turns = 0
                    continue
                busy_turns += 1
                if busy_turns >= _BUSY_TURNS_BEFORE_WAIT and self._has_wait_targets():
                    # Only renderd can settle what's left, and /wait blocks.
                    # Sent only after many turns, so a flow yielding through
                    # a short computation keeps its sleeps and invokes in
                    # one batch.
                    busy_turns = 0
                    if not self._settle_next_batch():
                        break
        finally:
            self._teardown(loop)
        if self._failure.error is not None:
            raise self._failure.error
        # A cancelled attempt leaves main cancelled, which raises
        # CancelledError here.
        return main.result()

    def _settle_next_batch(self) -> bool:
        """Settle what the blocked flow waits on, in the order TypeScript's
        settleNextBatch does: the next recorded batch, else the first inline
        step to finish, else a /wait on every sleep, invoke and signal the
        flow awaits. Returns False when the attempt must stop instead."""
        try:
            return self._settle_or_stop()
        except ExecutionError as error:
            # A divergence or a failed write: the run failure, already set.
            self._failure.stop(error)
            return False

    def _settle_or_stop(self) -> bool:
        if self._recorded_batches:
            self._serve_recorded_batch()
            return True
        if self._running:
            return self._take_step_results()
        targets = sorted(
            (key for key, (future, _) in self._waiting.items() if not future.done()),
            key=lambda key: key.seq,
        )
        if not targets:
            self._failure.stop(TerminalFlowError(_NOT_A_CTX_CALL))
            return False
        # Sent from the flow thread: the flow loop is idle by construction.
        result = self._journal.wait(targets, self._next_batch)
        if result.action == "suspending":
            self._failure.stop(FlowSuspended())
            return False
        self._next_batch += 1
        if self._cancelled:
            # Cancelled while renderd held /wait open: the flow doesn't
            # resume past it.
            return False
        for finished in sorted(result.finished, key=lambda f: f.step_key.seq):
            waiting = self._waiting.get(finished.step_key)
            if waiting is not None:
                self._settle(waiting[0], self._outcome(waiting[0], finished))
        return True

    def _settle_without_blocking(self) -> bool:
        """Between turns of a flow that keeps yielding, settle what needs no
        wait. Returns whether anything settled."""
        # The first run sent /wait only for steps the flow awaited, so a
        # batch with a step that's called but not awaited waits for a block
        # point, where it's served or found to diverge.
        if self._recorded_batches and all(
            key in self._held and key in self._waiting
            for key in self._recorded_batches[0][1]
        ):
            try:
                self._serve_recorded_batch()
            except ExecutionError as error:
                self._failure.stop(error)
            return True
        if self._running and not self._step_results.empty():
            # Only the driver takes from the queue, so this doesn't block.
            # A None here is a cancel, whose flag the driver checks next.
            self._take_step_results()
            return True
        return False

    def _has_wait_targets(self) -> bool:
        """Whether the flow awaits a sleep or invoke only renderd can settle,
        with no inline step that could settle first."""
        return not self._running and any(
            not future.done() for future, _ in self._waiting.values()
        )

    def _take_step_results(self) -> bool:
        """Block until an inline step finishes, then hand every finished
        step's result to the flow in seq order. Returns False when woken to
        stop instead."""
        results: list[_StepResult] = []
        item = self._step_results.get()
        while True:
            if item is None:
                return False
            results.append(item)
            try:
                item = self._step_results.get_nowait()
            except queue.Empty:
                break
        for seq, error, value in sorted(results, key=lambda r: r[0]):
            waiter = self._running.get(seq)
            if waiter is None or waiter.done():
                continue
            if error is None:
                waiter.set_result(value)
            elif isinstance(error, asyncio.CancelledError):
                waiter.cancel()
            else:
                waiter.set_exception(error)
        return True

    def _teardown(self, loop: _FlowLoop) -> None:
        """ctx calls made during teardown raise CancelledError."""
        self._tearing_down = True
        for task in list(loop._tasks):
            task.cancel()
        _run_bounded(loop)
        survivors = [task for task in loop._tasks if not task.done()]
        if survivors:
            logger.warning(
                "%d task(s) were still waiting when the flow attempt ended: %s",
                len(survivors),
                sorted(task.get_name() for task in survivors),
            )
        # The flow's task factory may start tasks eagerly, which needs a
        # running loop; this one is created between runs.
        loop.set_task_factory(None)
        loop.create_task(loop.shutdown_asyncgens())
        _run_bounded(loop)
        loop.close()

    def settle_or_hold(
        self, future: StepFuture[Any], recorded_step: StepRecord
    ) -> None:
        """Defer a step a /wait completed until its batch is served, so replay
        settles steps in the order the first run did."""
        if recorded_step.completion_batch is None:
            future._settle(self._outcome(future, recorded_step))
        else:
            self._held[future._step_key] = (future, recorded_step)

    def _settle(self, future: StepFuture[Any], outcome: StepFutureOutcome[Any]) -> None:
        future._settle(outcome)
        waiting = self._waiting.get(future._step_key)
        if waiting is not None and not waiting[1].done():
            waiting[1].set_result(None)

    def _serve_recorded_batch(self) -> None:
        """Settle every step the lowest recorded batch completed, in seq
        order. Each must be a step this replay has called and is holding, or
        replay has diverged from the run that recorded the batch."""
        batch, step_keys = self._recorded_batches.popleft()
        for key in step_keys:
            # A called sleep, invoke or signal is held until its batch, and
            # history records each step in at most one batch. A key that
            # isn't held is a step this replay hasn't called, or an inline
            # step, which settles at its call even if a batch recorded it.
            if key not in self._held:
                raise self._failure.stop(
                    DeterminismError(
                        DeterminismDetails(
                            step_key=key,
                            kind=DeterminismKind.TYPE,
                            expected=f"a wait on step {_seqs(step_keys)}, "
                            f"which wait batch {batch} completed",
                            actual=f"a wait before step {key.seq} was called",
                        )
                    )
                )
        records = [self._held[key][1] for key in step_keys]
        attempts = sorted({record.workflow_attempt for record in records})
        if len(attempts) > 1:
            # One /wait answers for one attempt, so its steps share one.
            raise self._failure.stop(
                DeterminismError(
                    DeterminismDetails(
                        step_key=step_keys[0],
                        kind=DeterminismKind.TYPE,
                        expected=f"one workflow attempt in wait batch {batch}",
                        actual=f"steps from workflow attempts "
                        f"{', '.join(str(a) for a in attempts)}",
                    )
                )
            )
        for key in sorted(step_keys, key=lambda k: k.seq):
            held_future, recorded_step = self._held.pop(key)
            self._settle(held_future, self._outcome(held_future, recorded_step))

    def _outcome(
        self, future: StepFuture[Any], finished: StepRecord | FinishedStep
    ) -> StepFutureOutcome[Any]:
        """A finished step's outcome. Keeps the wire error, as a replayed
        step's record does."""
        if finished.error is not None:
            return StepFutureOutcome(error=finished.error)
        match future._kind:
            case StepType.INVOKED:
                call = "invoke"
            case StepType.SIGNAL:
                # A signal's payload is encoded like a task result.
                call = "wait_for_signal"
            case StepType.SLEEP:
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


def _seqs(step_keys: tuple[StepKey, ...]) -> str:
    return ", ".join(str(key.seq) for key in step_keys)


def _completion_batches(
    history: History,
) -> deque[tuple[int, tuple[StepKey, ...]]]:
    by_batch: dict[int, list[StepKey]] = {}
    for step in history.steps:
        if step.completed_at is not None and step.completion_batch is not None:
            by_batch.setdefault(step.completion_batch, []).append(step.step_key)
    return deque((batch, tuple(by_batch[batch])) for batch in sorted(by_batch))


def _child_output(output: str | None) -> Any:
    if not output:
        return None
    return serializers.task_result(serializers.decode(output))
