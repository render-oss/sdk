from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.task_data_type_1 import TaskDataType1


T = TypeVar("T", bound="Schedule")


@_attrs_define
class Schedule:
    """A cron schedule that runs a task or flow with saved input.

    Attributes:
        id (str):  Example: sch-d0hp8fs9c44c73a6f1qg.
        workflow_id (str):  Example: wfl-d0hp8fs9c44c73a6f1qg.
        task_name (str):  Example: nightly-ingest.
        name (str):  Example: Nightly ingest.
        cron_expression (str): A standard five-field cron expression: minute, hour, day of month, month, and day of
            week. Evaluated in UTC. Example: 23 1 * * *.
        input_ (list[Any] | TaskDataType1): Input data for a task. Can be either an array (for positional arguments) or
            an object (for named parameters).
        created_at (datetime.datetime):
        updated_at (datetime.datetime):
        description (str | Unset):
        next_run_at (datetime.datetime | Unset): When the schedule next runs. Absent if it has no future run.
        last_dispatch_error (str | Unset): Why the schedule most recently failed to start a run.
        last_dispatch_error_at (datetime.datetime | Unset): When the schedule most recently failed to start a run.
    """

    id: str
    workflow_id: str
    task_name: str
    name: str
    cron_expression: str
    input_: list[Any] | TaskDataType1
    created_at: datetime.datetime
    updated_at: datetime.datetime
    description: str | Unset = UNSET
    next_run_at: datetime.datetime | Unset = UNSET
    last_dispatch_error: str | Unset = UNSET
    last_dispatch_error_at: datetime.datetime | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        workflow_id = self.workflow_id

        task_name = self.task_name

        name = self.name

        cron_expression = self.cron_expression

        input_: dict[str, Any] | list[Any]
        if isinstance(self.input_, list):
            input_ = self.input_

        else:
            input_ = self.input_.to_dict()

        created_at = self.created_at.isoformat()

        updated_at = self.updated_at.isoformat()

        description = self.description

        next_run_at: str | Unset = UNSET
        if not isinstance(self.next_run_at, Unset):
            next_run_at = self.next_run_at.isoformat()

        last_dispatch_error = self.last_dispatch_error

        last_dispatch_error_at: str | Unset = UNSET
        if not isinstance(self.last_dispatch_error_at, Unset):
            last_dispatch_error_at = self.last_dispatch_error_at.isoformat()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "workflowId": workflow_id,
                "taskName": task_name,
                "name": name,
                "cronExpression": cron_expression,
                "input": input_,
                "createdAt": created_at,
                "updatedAt": updated_at,
            }
        )
        if description is not UNSET:
            field_dict["description"] = description
        if next_run_at is not UNSET:
            field_dict["nextRunAt"] = next_run_at
        if last_dispatch_error is not UNSET:
            field_dict["lastDispatchError"] = last_dispatch_error
        if last_dispatch_error_at is not UNSET:
            field_dict["lastDispatchErrorAt"] = last_dispatch_error_at

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.task_data_type_1 import TaskDataType1  # noqa: PLC0415

        d = dict(src_dict)
        id = d.pop("id")

        workflow_id = d.pop("workflowId")

        task_name = d.pop("taskName")

        name = d.pop("name")

        cron_expression = d.pop("cronExpression")

        def _parse_input_(data: object) -> list[Any] | TaskDataType1:
            try:
                if not isinstance(data, list):
                    raise TypeError()
                componentsschemas_task_data_type_0 = cast(list[Any], data)

                return componentsschemas_task_data_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            if not isinstance(data, dict):
                raise TypeError()
            componentsschemas_task_data_type_1 = TaskDataType1.from_dict(data)

            return componentsschemas_task_data_type_1

        input_ = _parse_input_(d.pop("input"))

        created_at = datetime.datetime.fromisoformat(d.pop("createdAt"))

        updated_at = datetime.datetime.fromisoformat(d.pop("updatedAt"))

        description = d.pop("description", UNSET)

        _next_run_at = d.pop("nextRunAt", UNSET)
        next_run_at: datetime.datetime | Unset
        if isinstance(_next_run_at, Unset):
            next_run_at = UNSET
        else:
            next_run_at = datetime.datetime.fromisoformat(_next_run_at)

        last_dispatch_error = d.pop("lastDispatchError", UNSET)

        _last_dispatch_error_at = d.pop("lastDispatchErrorAt", UNSET)
        last_dispatch_error_at: datetime.datetime | Unset
        if isinstance(_last_dispatch_error_at, Unset):
            last_dispatch_error_at = UNSET
        else:
            last_dispatch_error_at = datetime.datetime.fromisoformat(_last_dispatch_error_at)

        schedule = cls(
            id=id,
            workflow_id=workflow_id,
            task_name=task_name,
            name=name,
            cron_expression=cron_expression,
            input_=input_,
            created_at=created_at,
            updated_at=updated_at,
            description=description,
            next_run_at=next_run_at,
            last_dispatch_error=last_dispatch_error,
            last_dispatch_error_at=last_dispatch_error_at,
        )

        schedule.additional_properties = d
        return schedule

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
