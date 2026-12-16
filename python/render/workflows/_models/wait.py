"""The /wait request a blocked flow sends, and its answer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from render.workflows._models.step import StepError, StepKey
from render.workflows._models.wire import parse_base64


@dataclass(frozen=True)
class FinishedStep:
    """A step that /wait found complete."""

    step_key: StepKey
    output: str | None = None
    """The step's JSON output, decoded from the wire's base64."""
    error: StepError | None = None


@dataclass(frozen=True)
class WaitResult:
    action: Literal["proceed", "suspending"]
    """"proceed": at least one target is complete. "suspending": none is,
    and renderd is suspending the attempt and will stop the process."""
    finished: tuple[FinishedStep, ...] = ()


def wait_request(targets: list[StepKey], batch: int) -> dict[str, Any]:
    # renderd reads each step and derives what to wait on from it.
    return {
        "targets": [{"step_key": key.to_dict()} for key in targets],
        "completion_batch": batch,
    }


def wait_result(targets: list[StepKey], d: dict[str, Any]) -> WaitResult:
    action = d.get("action")
    if action == "suspending":
        return WaitResult(action="suspending")
    if action != "proceed":
        raise ValueError(f"invalid wait action: {action!r}")
    # Matched by step key, so a reordered answer can't swap results.
    by_key: dict[StepKey, dict[str, Any]] = {}
    for item in d.get("results") or []:
        step_key = StepKey.from_dict(item["step_key"])
        if step_key in by_key:
            raise ValueError(f"wait answered {step_key} more than once")
        by_key[step_key] = item
    if by_key.keys() != set(targets):
        raise ValueError(
            f"wait answered {sorted(by_key, key=_order)} "
            f"for targets {sorted(targets, key=_order)}"
        )
    finished = []
    for step_key in targets:
        item = by_key[step_key]
        if not item.get("resolved"):
            continue
        result = item.get("result") or {}
        finished.append(
            FinishedStep(
                step_key=step_key,
                output=parse_base64(result["output"]) if result.get("output") else None,
                error=StepError.from_dict(result["error"])
                if result.get("error")
                else None,
            )
        )
    if not finished:
        raise ValueError("a proceed wait must resolve at least one target")
    return WaitResult(action="proceed", finished=tuple(finished))


def _order(key: StepKey) -> tuple[int, str]:
    return key.seq, key.sub_key
