"""The event loop a flow attempt's code runs on."""

from __future__ import annotations

import asyncio
import collections
import logging
import sys
import time
import weakref
from asyncio import events
from collections.abc import Callable, Coroutine, Generator
from contextvars import Context
from typing import TYPE_CHECKING, Any, NoReturn, TypeVar

from render.client.errors import TerminalFlowError

if TYPE_CHECKING:
    from render.workflows._utils.step_journal import RunFailure

logger = logging.getLogger(__name__)

_T = TypeVar("_T")

_NOT_DURABLE_TIMER = (
    "asyncio timers aren't durable, so a flow can't use asyncio.sleep with a "
    "delay, asyncio.timeout, or wait_for with a timeout. Use ctx.sleep"
)


def _not_durable_io(name: str) -> str:
    return (
        f"Flow code can't call loop.{name}: threads, sockets and subprocesses "
        f"aren't durable in a flow. Do this in ctx.step"
    )


def _rejected(name: str) -> Callable[..., NoReturn]:
    def method(self: _FlowLoop, *args: Any, **kwargs: Any) -> NoReturn:
        self._reject(_not_durable_io(name))

    method.__name__ = name
    return method


class _FlowLoop(asyncio.AbstractEventLoop):
    """
    An event loop with a ready queue and nothing else: no selector, no timers
    and no other threads. The flow is blocked exactly when the queue is
    empty.

    Anything that would need a selector, a timer or a thread fails the run
    through its RunFailure, so it stays failed even if flow code catches the
    error.
    """

    def __init__(self, failure: RunFailure) -> None:
        self._failure = failure
        self._ready: collections.deque[asyncio.Handle] = collections.deque()
        self._tasks: set[asyncio.Task[Any]] = set()
        """Strong references to the loop's tasks, so none is collected while
        pending and teardown can cancel each one."""
        self._asyncgens: weakref.WeakSet[Any] = weakref.WeakSet()
        self._closed = False
        self._debug = False
        self._task_factory: Any = None
        self._exception_handler: Any = None

    def _reject(self, message: str) -> NoReturn:
        raise self._failure.stop(TerminalFlowError(message))

    def call_soon(
        self,
        callback: Callable[..., object],
        *args: Any,
        context: Context | None = None,
    ) -> asyncio.Handle:
        handle = asyncio.Handle(callback, args, self, context)
        self._ready.append(handle)
        return handle

    def call_later(
        self,
        delay: float,
        callback: Callable[..., object],
        *args: Any,
        context: Context | None = None,
    ) -> asyncio.TimerHandle:
        if delay > 0:
            self._reject(_NOT_DURABLE_TIMER)
        # Due now, so it runs in turn with the ready callbacks.
        handle = asyncio.TimerHandle(self.time(), callback, args, self, context)
        self._ready.append(handle)
        return handle

    def call_at(
        self,
        when: float,
        callback: Callable[..., object],
        *args: Any,
        context: Context | None = None,
    ) -> asyncio.TimerHandle:
        return self.call_later(when - self.time(), callback, *args, context=context)

    def time(self) -> float:
        return time.monotonic()

    def create_future(self) -> asyncio.Future[Any]:
        return asyncio.Future(loop=self)

    def create_task(
        self,
        coro: Generator[Any, None, _T] | Coroutine[Any, Any, _T],
        *,
        name: str | None = None,
        context: Context | None = None,
        **kwargs: Any,
    ) -> asyncio.Task[_T]:
        if self._task_factory is None:
            task: asyncio.Task[_T] = asyncio.Task(
                coro, loop=self, name=name, context=context, **kwargs
            )
        else:
            if context is not None:
                kwargs["context"] = context
            task = self._task_factory(self, coro, **kwargs)
            if name is not None:
                task.set_name(name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def set_task_factory(self, factory: Any) -> None:
        self._task_factory = factory

    def get_task_factory(self) -> Any:
        return self._task_factory

    def _timer_handle_cancelled(self, handle: asyncio.TimerHandle) -> None:
        pass

    def is_running(self) -> bool:
        return True

    def is_closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        self._closed = True

    def get_debug(self) -> bool:
        return self._debug

    def set_debug(self, enabled: bool) -> None:
        self._debug = enabled

    def get_exception_handler(self) -> Any:
        return self._exception_handler

    def set_exception_handler(self, handler: Any) -> None:
        self._exception_handler = handler

    def default_exception_handler(self, context: dict[str, Any]) -> None:
        message = context.get("message") or "Unhandled exception in a flow"
        exception = context.get("exception")
        details = {
            k: v for k, v in context.items() if k not in ("message", "exception")
        }
        logger.error(
            "%s %s",
            message,
            details or "",
            exc_info=(type(exception), exception, exception.__traceback__)
            if isinstance(exception, BaseException)
            else None,
        )

    def call_exception_handler(self, context: dict[str, Any]) -> None:
        if self._exception_handler is None:
            self.default_exception_handler(context)
            return
        try:
            self._exception_handler(self, context)
        except Exception:
            logger.exception("The flow's exception handler raised")

    async def shutdown_asyncgens(self) -> None:
        if not self._asyncgens:
            return
        closing = list(self._asyncgens)
        self._asyncgens.clear()
        results = await asyncio.gather(
            *(agen.aclose() for agen in closing), return_exceptions=True
        )
        for result, agen in zip(results, closing, strict=True):
            if isinstance(result, Exception):
                self.call_exception_handler(
                    {
                        "message": f"an error occurred closing async generator {agen!r}",
                        "exception": result,
                        "asyncgen": agen,
                    }
                )

    async def shutdown_default_executor(self, timeout: float | None = None) -> None:
        pass

    def _asyncgen_firstiter(self, agen: Any) -> None:
        self._asyncgens.add(agen)

    def _asyncgen_finalizer(self, agen: Any) -> None:
        # An abandoned async generator closes on this loop at its next turn.
        self._asyncgens.discard(agen)
        if not self._closed:
            self.call_soon(self.create_task, agen.aclose())

    def run_forever(self) -> None:
        raise NotImplementedError("a flow loop runs only through its driver")

    def run_until_complete(self, future: Any) -> Any:
        raise NotImplementedError("a flow loop runs only through its driver")

    def stop(self) -> None:
        raise NotImplementedError("a flow loop runs only through its driver")

    def run_once(self) -> bool:
        """Run the callbacks ready now, as one turn of asyncio's loop does,
        and return whether more are ready. Callbacks they schedule wait for
        the next turn, so a flow that keeps yielding still returns control to
        the driver."""
        previous_loop = events._get_running_loop()
        previous_hooks = sys.get_asyncgen_hooks()
        events._set_running_loop(self)
        sys.set_asyncgen_hooks(
            firstiter=self._asyncgen_firstiter, finalizer=self._asyncgen_finalizer
        )
        try:
            for _ in range(len(self._ready)):
                handle = self._ready.popleft()
                if not handle.cancelled():
                    handle._run()
        finally:
            sys.set_asyncgen_hooks(*previous_hooks)
            events._set_running_loop(previous_loop)
        return bool(self._ready)

    def run_ready(self) -> None:
        """Run turns until nothing is ready. Only for tests: a flow that
        never stops yielding never returns from it."""
        while self.run_once():
            pass

    # Rejected: each needs a selector, a timer or another thread.

    call_soon_threadsafe = _rejected("call_soon_threadsafe")
    run_in_executor = _rejected("run_in_executor")
    set_default_executor = _rejected("set_default_executor")
    getaddrinfo = _rejected("getaddrinfo")
    getnameinfo = _rejected("getnameinfo")
    create_connection = _rejected("create_connection")
    create_server = _rejected("create_server")
    create_unix_connection = _rejected("create_unix_connection")
    create_unix_server = _rejected("create_unix_server")
    create_datagram_endpoint = _rejected("create_datagram_endpoint")
    connect_accepted_socket = _rejected("connect_accepted_socket")
    start_tls = _rejected("start_tls")
    sendfile = _rejected("sendfile")
    sock_recv = _rejected("sock_recv")
    sock_recv_into = _rejected("sock_recv_into")
    sock_recvfrom = _rejected("sock_recvfrom")
    sock_recvfrom_into = _rejected("sock_recvfrom_into")
    sock_sendall = _rejected("sock_sendall")
    sock_sendto = _rejected("sock_sendto")
    sock_connect = _rejected("sock_connect")
    sock_accept = _rejected("sock_accept")
    sock_sendfile = _rejected("sock_sendfile")
    add_reader = _rejected("add_reader")
    remove_reader = _rejected("remove_reader")
    add_writer = _rejected("add_writer")
    remove_writer = _rejected("remove_writer")
    connect_read_pipe = _rejected("connect_read_pipe")
    connect_write_pipe = _rejected("connect_write_pipe")
    subprocess_exec = _rejected("subprocess_exec")
    subprocess_shell = _rejected("subprocess_shell")
    add_signal_handler = _rejected("add_signal_handler")
    remove_signal_handler = _rejected("remove_signal_handler")
