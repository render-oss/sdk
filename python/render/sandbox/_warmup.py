"""Helpers for the sandbox proxy client, in async and sync pairs."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import Callable

import httpx2

# Holds each warm-up task until it finishes, so it isn't garbage collected.
_tasks: set[asyncio.Task[None]] = set()


def awarm_connect_host(
    proxy: Callable[[], httpx2.AsyncClient], host: str | None
) -> None:
    """Connect to the sandbox's proxy host in the background while it starts.

    The first request to a new host is slow, and exec reuses the open connection.
    """
    if not host:
        return
    client = proxy()

    async def warm() -> None:
        # A failed warm-up only costs the head start, so it never reaches the caller.
        with contextlib.suppress(Exception):
            await client.get(f"https://{host}/warmup", timeout=30.0)

    task = asyncio.create_task(warm())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def warm_connect_host(proxy: Callable[[], httpx2.Client], host: str | None) -> None:
    """Connect to the sandbox's proxy host in a background thread while it starts.

    The first request to a new host is slow, and exec reuses the open connection.
    """
    if not host:
        return
    client = proxy()

    def warm() -> None:
        # A failed warm-up only costs the head start, so it never reaches the caller.
        with contextlib.suppress(Exception):
            client.get(f"https://{host}/warmup", timeout=30.0)

    threading.Thread(target=warm, daemon=True).start()


def arunning_loop() -> asyncio.AbstractEventLoop | None:
    """Return the running event loop, which the async proxy client is bound to."""
    return asyncio.get_running_loop()


def running_loop() -> asyncio.AbstractEventLoop | None:
    """Return None. The sync proxy client is not bound to an event loop."""
    return None
