"""The result of a flow's ctx call, which may still be running."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, Literal, TypeVar

from render.workflows._models.step import StepError, StepKey, StepType

T = TypeVar("T")


@dataclass(frozen=True)
class StepFutureOutcome(Generic[T]):
    """A finished step's value, or the error step history recorded for it."""

    value: T | None = None
    error: StepError | None = None


class StepFuture(Generic[T]):
    """
    A step a flow started, which may still be running.

    Internal to ctx. Flows never see it.
    """

    def __init__(
        self,
        step_key: StepKey,
        kind: Literal[StepType.INVOKED, StepType.SLEEP, StepType.SIGNAL],
        label: str,
    ) -> None:
        self._step_key = step_key
        self._kind = kind
        self._label = label
        self._outcome: StepFutureOutcome[T] | None = None

    def done(self) -> bool:
        """Whether the step has finished, without waiting."""
        return self._outcome is not None

    def __repr__(self) -> str:
        state = "done" if self.done() else "running"
        return f"<StepFuture {self._label} seq={self._step_key.seq} {state}>"

    def _settle(self, outcome: StepFutureOutcome[T]) -> None:
        # Step history keeps a step's first outcome, so the future does too.
        if self._outcome is None:
            self._outcome = outcome

    def _settled(self) -> StepFutureOutcome[T]:
        outcome = self._outcome
        if outcome is None:
            # Unreachable without a bug in the SDK or in renderd's /wait
            # answer, so not a typed error.
            raise RuntimeError(f"{self!r} has not finished")
        return outcome
