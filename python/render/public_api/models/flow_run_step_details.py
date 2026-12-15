from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.flow_run_step_status import FlowRunStepStatus
from ..models.flow_run_step_type import FlowRunStepType
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.flow_run_step_attempt import FlowRunStepAttempt


T = TypeVar("T", bound="FlowRunStepDetails")


@_attrs_define
class FlowRunStepDetails:
    """
    Attributes:
        seq (int): The step's position in the flow run. Steps are numbered densely in the order the flow started them.
        step_key (str): The SDK's key for the step.
        type_ (FlowRunStepType): The kind of step. `inline` runs a function inside the flow's process and retries in
            place. `detached` runs a registered task as its own task run. `sleep` is a durable sleep. `signal` waits for a
            signal sent to the flow run.
        status (FlowRunStepStatus): `running` until the step records an outcome, then `succeeded` or `failed`.
        started_at (datetime.datetime):
        failed_attempts (list[FlowRunStepAttempt] | Unset):
        name (str | Unset): The function, task or signal channel the step refers to. Omitted for steps that have none,
            such as sleeps.
        completed_at (datetime.datetime | Unset):
        wake_at (datetime.datetime | Unset): For sleep steps, when the sleep ends.
        child_task_run_id (str | Unset): For detached steps, the ID of the task run the step started. Example:
            trn-d0hp8fs9c44c73a6f1qg.
        input_ (Any | Unset): The step's input. For detached steps, the input of the child task run.
        result (Any | Unset): The step's result. Present only when the step succeeded; null when the step returned no
            value.
        error (str | Unset): Error message if the step failed.
    """

    seq: int
    step_key: str
    type_: FlowRunStepType
    status: FlowRunStepStatus
    started_at: datetime.datetime
    failed_attempts: list[FlowRunStepAttempt] | Unset = UNSET
    name: str | Unset = UNSET
    completed_at: datetime.datetime | Unset = UNSET
    wake_at: datetime.datetime | Unset = UNSET
    child_task_run_id: str | Unset = UNSET
    input_: Any | Unset = UNSET
    result: Any | Unset = UNSET
    error: str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        seq = self.seq

        step_key = self.step_key

        type_ = self.type_.value

        status = self.status.value

        started_at = self.started_at.isoformat()

        failed_attempts: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.failed_attempts, Unset):
            failed_attempts = []
            for failed_attempts_item_data in self.failed_attempts:
                failed_attempts_item = failed_attempts_item_data.to_dict()
                failed_attempts.append(failed_attempts_item)

        name = self.name

        completed_at: str | Unset = UNSET
        if not isinstance(self.completed_at, Unset):
            completed_at = self.completed_at.isoformat()

        wake_at: str | Unset = UNSET
        if not isinstance(self.wake_at, Unset):
            wake_at = self.wake_at.isoformat()

        child_task_run_id = self.child_task_run_id

        input_ = self.input_

        result = self.result

        error = self.error

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "seq": seq,
                "stepKey": step_key,
                "type": type_,
                "status": status,
                "startedAt": started_at,
            }
        )
        if failed_attempts is not UNSET:
            field_dict["failedAttempts"] = failed_attempts
        if name is not UNSET:
            field_dict["name"] = name
        if completed_at is not UNSET:
            field_dict["completedAt"] = completed_at
        if wake_at is not UNSET:
            field_dict["wakeAt"] = wake_at
        if child_task_run_id is not UNSET:
            field_dict["childTaskRunId"] = child_task_run_id
        if input_ is not UNSET:
            field_dict["input"] = input_
        if result is not UNSET:
            field_dict["result"] = result
        if error is not UNSET:
            field_dict["error"] = error

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.flow_run_step_attempt import FlowRunStepAttempt  # noqa: PLC0415

        d = dict(src_dict)
        seq = d.pop("seq")

        step_key = d.pop("stepKey")

        type_ = FlowRunStepType(d.pop("type"))

        status = FlowRunStepStatus(d.pop("status"))

        started_at = datetime.datetime.fromisoformat(d.pop("startedAt"))

        _failed_attempts = d.pop("failedAttempts", UNSET)
        failed_attempts: list[FlowRunStepAttempt] | Unset = UNSET
        if _failed_attempts is not UNSET:
            failed_attempts = []
            for failed_attempts_item_data in _failed_attempts:
                failed_attempts_item = FlowRunStepAttempt.from_dict(failed_attempts_item_data)

                failed_attempts.append(failed_attempts_item)

        name = d.pop("name", UNSET)

        _completed_at = d.pop("completedAt", UNSET)
        completed_at: datetime.datetime | Unset
        if isinstance(_completed_at, Unset):
            completed_at = UNSET
        else:
            completed_at = datetime.datetime.fromisoformat(_completed_at)

        _wake_at = d.pop("wakeAt", UNSET)
        wake_at: datetime.datetime | Unset
        if isinstance(_wake_at, Unset):
            wake_at = UNSET
        else:
            wake_at = datetime.datetime.fromisoformat(_wake_at)

        child_task_run_id = d.pop("childTaskRunId", UNSET)

        input_ = d.pop("input", UNSET)

        result = d.pop("result", UNSET)

        error = d.pop("error", UNSET)

        flow_run_step_details = cls(
            seq=seq,
            step_key=step_key,
            type_=type_,
            status=status,
            started_at=started_at,
            failed_attempts=failed_attempts,
            name=name,
            completed_at=completed_at,
            wake_at=wake_at,
            child_task_run_id=child_task_run_id,
            input_=input_,
            result=result,
            error=error,
        )

        flow_run_step_details.additional_properties = d
        return flow_run_step_details

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
