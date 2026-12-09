"""Encoding helpers for inline flow steps."""

from __future__ import annotations

import base64
import json
from datetime import datetime

from render.client.errors import RenderError
from render.workflows._models.step import (
    Payload,
    StepAttempt,
    StepAttemptData,
    StepError,
    StepKey,
)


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


def payload(value: str) -> Payload:
    return Payload(data=to_wire(value))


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
        error=payload(json.dumps(error.to_dict())),
        data=StepAttemptData(workflow_attempt=workflow_attempt),
    )
