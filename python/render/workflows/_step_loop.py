"""The thread and event loop a flow attempt's steps run on."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import inspect
import logging
from collections.abc import Awaitable, Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")

_CLEANUP_SECONDS = 1.0
"""How long cancelled tasks get to finish before the step or attempt moves on."""

_CLOSE_SECONDS = 3 * _CLEANUP_SECONDS
"""How long close() waits for the step thread, which takes up to about twice
_CLEANUP_SECONDS to shut the loop down."""


class _StepLoop:
    """
    The thread a flow attempt's steps run on, and one event loop shared by
    every async step, so a client bound to the loop, such as an
    ``httpx.AsyncClient``, works in each of them.

    Steps run here, not on the flow's event loop (``_FlowLoop``), because
    that loop has no selector, timers or threads, so it can't run a step that
    does I/O. A sync step that blocks here doesn't block the flow's driver,
    which keeps watching for a cancel while the step runs.

    The thread runs one call at a time, and the loop runs on it only while an
    async step runs.
    """

    def __init__(self) -> None:
        self._thread: ThreadPoolExecutor | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[Any] | None = None
        self._cancelled = False
        self._closed = False

    def submit(self, fn: Callable[..., T], /, *args: Any) -> Future[T]:
        """Runs fn with the caller's context variables. Returns at once:
        nothing waits on the returned Future, so fn hands off its own
        result."""
        if self._closed:
            raise RuntimeError("the flow attempt's step loop is closed")
        if self._thread is None:
            self._thread = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="render-flow-steps"
            )
        context = contextvars.copy_context()

        def call() -> T:
            return context.run(fn, *args)

        return self._thread.submit(call)

    def run(self, awaitable: Awaitable[Any], step_name: str) -> Any:
        """Block until the step's awaitable finishes on the loop, with the
        calling thread's context variables. Runs on the step thread. Raises
        CancelledError once cancel() has been called. A step that cancels
        itself raises RuntimeError.
        """
        if self._cancelled:
            _discard(awaitable)
            raise asyncio.CancelledError()
        loop = self._loop_or_start()
        task = loop.create_task(
            self._drive(awaitable, step_name), context=contextvars.copy_context()
        )
        try:
            return loop.run_until_complete(task)
        except asyncio.CancelledError as cancelled:
            if self._cancelled:
                # A BaseException, so the flow stops instead of recording a
                # step failure.
                raise
            # The step cancelled itself, such as by awaiting a cancelled
            # task: an ordinary failure, recorded and retried.
            raise RuntimeError("step's awaitable was cancelled") from cancelled

    def cancel(self) -> None:
        """Cancel the running step, and every step after. Safe to call from
        any thread."""
        self._cancelled = True
        task = self._task
        if task is not None:
            # The loop may have closed after the step finished.
            with contextlib.suppress(RuntimeError):
                task.get_loop().call_soon_threadsafe(task.cancel)

    def close(self) -> None:
        """Cancel what the steps left running, close the loop and let the step
        thread go. Takes at most about _CLOSE_SECONDS, even if a task ignores
        its cancellation or a cancelled step is still running."""
        thread, self._closed = self._thread, True
        if thread is None:
            return
        try:
            # The loop shuts down on the thread that runs it, after any step
            # still running there.
            thread.submit(self._close_loop).result(timeout=_CLOSE_SECONDS)
        except TimeoutError:
            logger.warning("A step was still running when the flow attempt ended")
        finally:
            thread.shutdown(wait=False)

    def _close_loop(self) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.run_until_complete(_shut_down())
        finally:
            # Doesn't wait for the default executor's threads.
            loop.close()

    def _loop_or_start(self) -> asyncio.AbstractEventLoop:
        if self._closed:
            raise RuntimeError("the flow attempt's step loop is closed")
        if self._loop is None:
            # Not the thread's current loop, which an asyncio.run in a sync
            # step would reset to None.
            self._loop = asyncio.new_event_loop()
        return self._loop

    async def _drive(self, awaitable: Awaitable[Any], step_name: str) -> Any:
        self._task = asyncio.current_task()
        try:
            # cancel() may have run before this task existed.
            if self._cancelled:
                _discard(awaitable)
                raise asyncio.CancelledError()
            return await _run_step(awaitable, step_name)
        finally:
            self._task = None


def _discard(awaitable: Awaitable[Any]) -> None:
    if inspect.iscoroutine(awaitable):
        awaitable.close()


async def _run_step(awaitable: Awaitable[Any], step_name: str) -> Any:
    before = asyncio.all_tasks()
    try:
        return await awaitable
    finally:
        # A task the step started but didn't wait for would run on past the
        # step's recorded outcome, and wouldn't run again on replay.
        leftovers = asyncio.all_tasks() - before - {asyncio.current_task()}
        if leftovers:
            logger.warning(
                "Step %r returned with %d task(s) still running; cancelling %s. "
                "Await every task a step starts before it returns.",
                step_name,
                len(leftovers),
                sorted(t.get_name() for t in leftovers),
            )
            for task in leftovers:
                task.cancel()
            # A task that ignores its cancellation is left to close().
            await asyncio.wait(leftovers, timeout=_CLEANUP_SECONDS)


async def _shut_down() -> None:
    # asyncio.wait, unlike wait_for, returns at the timeout without waiting
    # for a task that ignores its cancellation.
    others = asyncio.all_tasks() - {asyncio.current_task()}
    if others:
        for task in others:
            task.cancel()
        _, pending = await asyncio.wait(others, timeout=_CLEANUP_SECONDS)
        if pending:
            logger.warning(
                "%d task(s) ignored their cancellation when the flow ended: %s",
                len(pending),
                sorted(t.get_name() for t in pending),
            )
    generators = asyncio.ensure_future(asyncio.get_running_loop().shutdown_asyncgens())
    _, pending = await asyncio.wait({generators}, timeout=_CLEANUP_SECONDS)
    if pending:
        logger.warning("An async generator was still closing when the flow ended")
