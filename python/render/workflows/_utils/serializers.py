"""Encoding helpers for inline flow steps."""

from __future__ import annotations

import base64
import functools
import json
from datetime import datetime
from types import ModuleType

from render.client.errors import RenderError, TerminalFlowError
from render.workflows._models.step import (
    Payload,
    StepAttempt,
    StepAttemptData,
    StepError,
    StepKey,
)
from render.workflows._models.wire import Serializer, zstd

# Only the encoder uses the level: any zstd decoder reads frames written at any
# level, so it can change without breaking the replay of older history.
ZSTD_LEVEL = 3

# Smaller values stay plain JSON. Below about 1 KiB zstd saves a few hundred
# bytes at most, and a value too small or too random to compress comes out
# larger than it went in.
MIN_COMPRESSED_BYTES = 1024


def encode(value: object) -> str:
    return json.dumps(value, allow_nan=False)


def decode(value: str) -> object:
    return json.loads(value)


def task_result(value: object) -> object:
    """A task's return value, from the one-item list its callback sent."""
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 1:
        raise RenderError(f"unexpected task result: {value!r}")
    return value[0]


def to_wire(value: str) -> str:
    """The base64 the socket API carries for encoded JSON."""
    return base64.b64encode(value.encode()).decode()


def step_payload(value: str) -> Payload:
    """An inline step's encoded input or output, compressed if it's large."""
    raw = value.encode()
    if len(raw) < MIN_COMPRESSED_BYTES:
        return Payload(data=base64.b64encode(raw).decode(), size=len(raw))
    codec = require_zstd()
    # renderd reads the uncompressed size from the frame header and rejects a
    # frame without one, so always write it rather than rely on the default.
    # One-shot compress() writes the whole value as a single frame, which the
    # header's size then covers.
    data = codec.compress(
        raw,
        options={
            codec.CompressionParameter.compression_level: ZSTD_LEVEL,
            codec.CompressionParameter.content_size_flag: 1,
        },
    )
    return Payload(
        data=base64.b64encode(data).decode(),
        serializer=Serializer.JSON_ZSTD,
        size=len(raw),
    )


@functools.cache
def require_zstd() -> ModuleType:
    """The zstd module that compresses step payloads.

    Raises:
        TerminalFlowError: This Python was built without zstd.
    """
    try:
        return zstd()
    except ImportError as e:
        # Python 3.14 includes compression.zstd only when it was built with
        # libzstd, and the backport doesn't install on 3.14.
        raise TerminalFlowError(
            "durable flow steps need zstd, and this Python was built without "
            "it. Use a Python 3.14 build that includes compression.zstd."
        ) from e


def final_attempt(
    error: StepError,
    *,
    session_id: str,
    step_key: StepKey,
    attempt: int,
    started_at: datetime,
    ended_at: datetime,
    workflow_attempt: int,
) -> StepAttempt:
    """The failed attempt that ends a step, with its error as a JSON payload."""
    return StepAttempt(
        session_id=session_id,
        key=step_key,
        attempt=attempt,
        started_at=started_at.isoformat(),
        ended_at=ended_at.isoformat(),
        error=Payload(data=to_wire(json.dumps(error.to_dict()))),
        data=StepAttemptData(workflow_attempt=workflow_attempt),
    )
