"""Background readers for sandbox processes, in async and sync flavors.

process.py starts its reader with astart and waits on it with ajoin. The
generated process_sync.py calls start and join instead, which run the reader on
a thread.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Coroutine
from typing import Any


def astart(func: Callable[[], Coroutine[Any, Any, None]]) -> asyncio.Task[None]:
    """Run func as a task on the running event loop."""
    return asyncio.create_task(func())


def start(func: Callable[[], None]) -> threading.Thread:
    """Run func on a daemon thread, so a process nobody waits on doesn't keep
    the interpreter alive."""
    thread = threading.Thread(target=func, name="render-sandbox-process", daemon=True)
    thread.start()
    return thread


async def ajoin(task: asyncio.Task[None]) -> None:
    """Wait for task to finish. Cancelling the caller doesn't cancel task."""
    await asyncio.shield(task)


def join(thread: threading.Thread) -> None:
    """Wait for thread to finish, unless the caller is that thread, as when a
    callback closes its own process."""
    if thread is not threading.current_thread():
        thread.join()


# The reader's handle, and the lock that orders a process's stdin writes. The
# sync names stand in for the async ones in process_sync.py.
AReader = asyncio.Task[None]
Reader = threading.Thread
ALock = asyncio.Lock
Lock = threading.Lock
