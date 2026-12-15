"""How a replayed flow step diverges from the step recorded in history."""

from __future__ import annotations

import json

from render.workflows._models.step import StepRecord, StepType
from render.workflows._models.task import DeterminismDetails, DeterminismKind

_DESCRIPTION_LIMIT = 500


def args_divergence(
    recorded: StepRecord,
    name: str,
    encoded_args: str,
    call_type: StepType = StepType.INLINE,
) -> DeterminismDetails | None:
    """How this call diverges from its recorded step, if it does."""
    actual_args = _canonical(encoded_args)
    recorded_name = recorded.task_name or ""
    recorded_input = recorded.input_
    recorded_args = (
        _canonical(recorded_input) if recorded_input else "[<missing recorded input>]"
    )

    kind = _type_divergence(recorded.type_, call_type)
    # Both sides are canonical JSON, so equal args compare equal as strings.
    if kind is None and (
        not recorded_input or (name, actual_args) != (recorded_name, recorded_args)
    ):
        kind = DeterminismKind.INPUT_HASH
    if kind is None:
        return None
    return DeterminismDetails(
        step_key=recorded.step_key,
        kind=kind,
        workflow_attempt=recorded.workflow_attempt,
        expected=_describe_recorded(recorded),
        actual=_describe(call_type, name, actual_args),
    )


def encoding_failure_divergence(
    recorded: StepRecord, name: str
) -> DeterminismDetails | None:
    """How this call, whose args failed to encode, diverges from its recorded
    step, if it does."""
    recorded_name = recorded.task_name or ""
    recorded_input = recorded.input_
    # A step without input can have a recorded encoding failure, or have
    # been cut off before recording it. Match the same call in either case.
    if (
        recorded.type_ is StepType.INLINE
        and recorded_name == name
        and not recorded_input
        and (recorded.completed_at is None or recorded.error is not None)
    ):
        return None

    return DeterminismDetails(
        step_key=recorded.step_key,
        kind=_type_divergence(recorded.type_) or DeterminismKind.INPUT_HASH,
        workflow_attempt=recorded.workflow_attempt,
        expected=_describe_recorded(recorded),
        actual=f"inline {name}(<input could not be encoded>)",
    )


def sleep_divergence(
    recorded: StepRecord, duration_ms: int
) -> DeterminismDetails | None:
    kind = _type_divergence(recorded.type_, StepType.SLEEP)
    if kind is None:
        if recorded.input_ and json.loads(recorded.input_) == duration_ms:
            return None
        kind = DeterminismKind.INPUT_HASH
    return DeterminismDetails(
        step_key=recorded.step_key,
        kind=kind,
        workflow_attempt=recorded.workflow_attempt,
        expected=_describe_recorded(recorded),
        actual=_describe_sleep(str(duration_ms)),
    )


def signal_divergence(recorded: StepRecord, channel: str) -> DeterminismDetails | None:
    kind = _type_divergence(recorded.type_, StepType.SIGNAL)
    if kind is None:
        if recorded.signal_channel == channel:
            return None
        kind = DeterminismKind.INPUT_HASH
    return DeterminismDetails(
        step_key=recorded.step_key,
        kind=kind,
        workflow_attempt=recorded.workflow_attempt,
        expected=_describe_recorded(recorded),
        actual=_describe_signal(channel),
    )


def _type_divergence(
    recorded_type: StepType, call_type: StepType = StepType.INLINE
) -> DeterminismKind | None:
    if recorded_type is call_type:
        return None
    if recorded_type is StepType.UNKNOWN:
        return DeterminismKind.UNKNOWN_TYPE
    return DeterminismKind.TYPE


def _canonical(encoded: str) -> str:
    """The encoded JSON with object keys sorted at every level."""
    return json.dumps(json.loads(encoded), sort_keys=True, separators=(",", ":"))


def _describe_recorded(recorded: StepRecord) -> str:
    if recorded.type_ is StepType.SLEEP:
        # A sleep's input is its duration, not an argument list.
        duration = (
            _canonical(recorded.input_)
            if recorded.input_
            else "<missing recorded input>"
        )
        return _describe_sleep(duration)
    if recorded.type_ is StepType.SIGNAL:
        return _describe_signal(recorded.signal_channel or "")
    args = (
        _canonical(recorded.input_) if recorded.input_ else "[<missing recorded input>]"
    )
    # _describe unwraps an argument list. Another type's input may not be one.
    if not args.startswith("["):
        args = f"[{args}]"
    return _describe(recorded.type_, recorded.task_name or "", args)


def _describe_sleep(duration_ms: str) -> str:
    return f"sleep({duration_ms}ms)"


def _describe_signal(channel: str) -> str:
    # A signal step's name is its channel, and it has no input.
    return _describe(StepType.SIGNAL, channel, "[]")


def _describe(step_type: StepType, name: str, canonical_args: str) -> str:
    # str-mixin enums format as "StepType.INLINE" on 3.11+, so use the value.
    call = f"{step_type.value} {name}({canonical_args[1:-1]})"
    if len(call) > _DESCRIPTION_LIMIT:
        return call[:_DESCRIPTION_LIMIT] + "…"
    return call
