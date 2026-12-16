"""The step history a flow attempt writes, kept in step with the SDK
server's."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, TypeVar

from render.client.errors import (
    ClientError,
    ExecutionError,
    FlowBadRequestError,
    FlowCancelledError,
    FlowLimitError,
    FlowUnreachableError,
    RateLimitError,
    ResponseParseError,
    ServerError,
    TerminalFlowError,
)
from render.client.errors import TimeoutError as SdkTimeoutError
from render.workflows._models.history import STEP_HISTORY_WINDOW, History
from render.workflows._models.step import (
    SignalRequest,
    SleepRequest,
    StepAttemptRecord,
    StepAttemptRequest,
    StepCompleteRequest,
    StepCompleteResponse,
    StepError,
    StepKey,
    StepOutcome,
    StepRecord,
    StepResult,
    StepStartRequest,
    StepSuccess,
    StepType,
)
from render.workflows._models.subtask import RunSubtaskRequest
from render.workflows._models.wait import WaitResult
from render.workflows._models.wire import UNSET
from render.workflows._utils import clock, serializers

if TYPE_CHECKING:
    from render.workflows.client import UDSClient
    from render.workflows.durable_context import StepContext

_R = TypeVar("_R")


class FlowSuspended(BaseException):
    """renderd is suspending the flow attempt and will stop the process.

    A BaseException, so ``except Exception`` in a flow doesn't catch it.
    """


class RunFailure:
    """What stops an attempt: a divergence from history, a step write the
    SDK server didn't take, or a suspension. Its type says how the attempt
    ends. It's kept, not just raised, so it stops the attempt even if the
    flow catches it: the next ctx call raises it again, and so does the
    context on exit.
    """

    error: ExecutionError | FlowSuspended | None = None

    def stop(
        self, error: ExecutionError | FlowSuspended
    ) -> ExecutionError | FlowSuspended:
        """Stop the attempt, returning the error to raise. An error replaces
        an earlier one only if it ranks higher in
        _RUN_FAILURE_ERROR_PRIORITY; otherwise the first error wins."""
        if self.error is None or (
            _run_failure_error_rank(error) < _run_failure_error_rank(self.error)
        ):
            self.error = error
        return self.error

    def raise_if_set(self) -> None:
        if self.error is not None:
            raise self.error


_RUN_FAILURE_ERROR_PRIORITY: tuple[type[BaseException], ...] = (
    # The user cancelled the run, and reporting any failure would overwrite
    # that.
    FlowCancelledError,
    # The attempt ends without a callback and replays later, so nothing it
    # did after suspending is reported.
    FlowSuspended,
    # Retrying won't fix the run, so it outranks a lost write the next
    # attempt could redo.
    TerminalFlowError,
)
"""Run failures from highest priority to lowest. Any other error ranks
last."""


def _run_failure_error_rank(error: ExecutionError | FlowSuspended) -> int:
    for rank, cls in enumerate(_RUN_FAILURE_ERROR_PRIORITY):
        if isinstance(error, cls):
            return rank
    return len(_RUN_FAILURE_ERROR_PRIORITY)


class StepJournal:
    """A flow attempt's step history, and the step writes that keep the
    SDK server's history in step with it.

    Each write is recorded before it's sent, as the SDK server records it. A
    write the SDK server doesn't take leaves its history behind what ran, so
    it fails the run, even if the flow catches the error.
    """

    _client: UDSClient
    _history: History
    """The validated history this attempt replays, empty on a first attempt,
    plus the step writes this attempt makes.
    """
    _session_id: str
    """The run's own task run id, which renderd keys step writes by."""
    _failure: RunFailure

    def __init__(
        self,
        client: UDSClient,
        history: History,
        *,
        session_id: str,
        failure: RunFailure,
    ) -> None:
        self._client = client
        self._history = history
        self._session_id = session_id
        self._failure = failure

    def step_state(self, step_key: StepKey) -> tuple[StepRecord | None, int]:
        """The step's record, if any, and the attempt a replay of it is on.

        Steps more than STEP_HISTORY_WINDOW behind it are dropped from
        history, so their payloads don't stay in memory for the rest of the
        attempt.
        """
        # Replay only reads the current step and the steps after it, so the
        # window is a margin, not something replay needs.
        self._history.truncate(step_key.seq - STEP_HISTORY_WINDOW)
        return self._history.get_step_state(step_key)

    def attempts(self, step_key: StepKey) -> list[StepAttemptRecord]:
        """The step's recorded failed attempts, in attempt order."""
        return self._history.attempts(step_key)

    def unconsumed_step(self, next_seq: int) -> StepRecord | None:
        """The first recorded step the attempt hasn't reached, or None."""
        return next(
            (s for s in self._history.steps if s.step_key.seq >= next_seq), None
        )

    def start(
        self, step_ctx: StepContext, encoded_input: str | None = None
    ) -> datetime:
        """Record that the step started, returning when it did."""
        started_at = clock.now()
        self._history.record_start(
            step_ctx.step_key,
            task_name=step_ctx.name,
            started_at=started_at,
            encoded_input=encoded_input,
        )
        self._send(
            lambda: self._client.step_start(
                StepStartRequest(
                    step_key=step_ctx.step_key,
                    task_name=step_ctx.name,
                    input_=(
                        serializers.to_wire(encoded_input)
                        if encoded_input is not None
                        else UNSET
                    ),
                    started_at=started_at.isoformat(),
                )
            )
        )
        return started_at

    def attempt_failed(
        self,
        step_ctx: StepContext,
        error: StepError,
        *,
        started_at: datetime,
        ended_at: datetime,
        retry_at: datetime,
    ) -> None:
        """Record a failed attempt that the step will retry locally, starting
        the next attempt at retry_at."""
        self._history.record_attempt(
            StepAttemptRecord(
                step_key=step_ctx.step_key,
                attempt=step_ctx.attempt,
                # renderd records the flow attempt. The SDK doesn't read it
                # back from its own writes.
                workflow_attempt=0,
                error=error,
                ended_at=ended_at,
                started_at=started_at,
            )
        )
        self._send(
            lambda: self._client.step_attempt(
                StepAttemptRequest(
                    step_key=step_ctx.step_key,
                    attempt=step_ctx.attempt,
                    error=error,
                    started_at=started_at.isoformat(),
                    retry_at=retry_at.isoformat(),
                )
            )
        )

    def complete(self, step_ctx: StepContext, output: str) -> StepResult | None:
        """Complete the step with its encoded output. Returns the outcome
        already recorded if this one lost, such as after a partition."""
        completed_at = self._completed_at(step_ctx.step_key)
        self._history.record_complete(
            step_ctx.step_key,
            completed_at=completed_at,
            output=output,
        )
        request = StepCompleteRequest(
            session_id=self._session_id,
            key=step_ctx.step_key,
            outcome=StepOutcome(
                completed_at=completed_at.isoformat(),
                result=StepSuccess(output=serializers.payload(output)),
            ),
        )
        return self._send_complete(request)

    def create_failed_attempt(
        self,
        step_ctx: StepContext,
        error: StepError,
        *,
        started_at: datetime,
        workflow_attempt: int,
    ) -> StepAttemptRecord:
        """Build the final attempt without writing or changing history."""
        return StepAttemptRecord(
            step_key=step_ctx.step_key,
            attempt=step_ctx.attempt,
            workflow_attempt=workflow_attempt,
            error=error,
            started_at=started_at,
            ended_at=self._completed_at(step_ctx.step_key),
        )

    def finish_attempt(self, attempt: StepAttemptRecord) -> StepResult | None:
        """Complete a step with this failure, preserving a replayed attempt's
        identity. Returns the outcome already recorded if this one lost."""
        outcome = StepOutcome(
            completed_at=attempt.ended_at.isoformat(),
            result=serializers.final_attempt(
                attempt.error,
                session_id=self._session_id,
                step_key=attempt.step_key,
                attempt=attempt.attempt,
                started_at=attempt.started_at or attempt.ended_at,
                ended_at=attempt.ended_at,
                workflow_attempt=attempt.workflow_attempt,
            ),
        )
        self._history.record_complete(
            attempt.step_key,
            completed_at=attempt.ended_at,
            error=attempt.error,
        )
        request = StepCompleteRequest(
            session_id=self._session_id, key=attempt.step_key, outcome=outcome
        )
        return self._send_complete(request)

    def _send_complete(self, request: StepCompleteRequest) -> StepResult | None:
        """Send a completion. A losing one adopts the outcome that won."""
        response = self._send(lambda: self._client.step_complete(request))
        if not isinstance(response, StepCompleteResponse) or response.applied:
            return None
        outcome = response.outcome
        if outcome is None:
            raise self._failure.stop(
                ExecutionError(
                    f"step {request.key.seq} completion was not applied, "
                    f"but the SDK server sent no recorded outcome",
                    type="flow",
                )
            )
        self._history.adopt_outcome(
            request.key, output=outcome.output, error=outcome.error
        )
        return outcome

    def sleep(self, step_ctx: StepContext, duration_ms: int) -> None:
        """Start a sleep, or post an open one again. renderd keeps the wake
        time it recorded first."""
        # renderd records the duration as the sleep's input.
        self._history.record_start(
            step_ctx.step_key,
            started_at=clock.now(),
            encoded_input=serializers.encode(duration_ms),
            type_=StepType.SLEEP,
        )
        self._send(
            lambda: self._client.step_sleep(
                SleepRequest(step_key=step_ctx.step_key, duration_ms=duration_ms)
            )
        )

    def signal(self, step_ctx: StepContext, channel: str) -> None:
        """Start a signal step. renderd answers without waiting for the
        signal, which arrives through /wait."""
        self._history.record_start(
            step_ctx.step_key,
            started_at=clock.now(),
            type_=StepType.SIGNAL,
            signal_channel=channel,
        )
        self._send(
            lambda: self._client.step_signal(
                SignalRequest(step_key=step_ctx.step_key, signal_channel=channel)
            )
        )

    def invoke(self, step_ctx: StepContext, encoded_args: str) -> None:
        self._history.record_start(
            step_ctx.step_key,
            task_name=step_ctx.name,
            started_at=clock.now(),
            encoded_input=encoded_args,
            type_=StepType.INVOKED,
        )
        request = RunSubtaskRequest(
            task_name=step_ctx.name,
            input_=serializers.to_wire(encoded_args),
            step_key=step_ctx.step_key,
        )
        self._send(
            lambda: self._client.run_flow_subtask(request), conflict_cancels=True
        )

    def wait(self, targets: list[StepKey], batch: int) -> WaitResult:
        """Wait on open steps and record each one renderd answers as
        complete."""
        result = self._send(lambda: self._client.wait(targets, batch))
        for finished in result.finished:
            if self._history.step(finished.step_key) is None:
                continue
            self._history.record_complete(
                finished.step_key,
                completed_at=self._completed_at(finished.step_key),
                output=finished.output,
                error=finished.error,
            )
        return result

    def _send(self, write: Callable[[], _R], *, conflict_cancels: bool = False) -> _R:
        """Send a step write, failing the run if the SDK server doesn't take
        it. With conflict_cancels, a 409 with no code stops the attempt as
        canceled."""
        try:
            return write()
        except Exception as e:
            match e:
                case ServerError() | SdkTimeoutError() | RateLimitError():
                    # Still failing after the client's own retries.
                    error: ExecutionError = FlowUnreachableError(str(e))
                case ResponseParseError():
                    # renderd answered in a shape the SDK can't read. Fails
                    # the run as a system error, as lost contact does.
                    error = FlowUnreachableError(str(e))
                case ClientError(code="run_cancelled"):
                    error = FlowCancelledError(str(e))
                case ClientError(status_code=409, code=None) if conflict_cancels:
                    error = FlowCancelledError(str(e))
                case ClientError(status_code=422):
                    # The API's LimitError: a flow limit the write
                    # exceeded.
                    body = e.json_body or {}
                    error = FlowLimitError(
                        str(e),
                        code=e.code,
                        limit=body.get("limit"),
                        value=body.get("value"),
                    )
                case ClientError():
                    error = FlowBadRequestError(str(e), code=e.code)
                case _:
                    # An error the client doesn't translate, e.g. an SDK bug.
                    error = ExecutionError(str(e), type="flow")
            raise self._failure.stop(error) from e

    def _completed_at(self, step_key: StepKey) -> datetime:
        """When the step completes: now, but never before it started."""
        now = clock.now()
        # A resumed step's start came from an earlier worker's clock, which can
        # be ahead of this one. The SDK server rejects a completion before the
        # start, so it completes at the start instead.
        record = self._history.step(step_key)
        if record is not None and now < record.started_at:
            return record.started_at
        return now
