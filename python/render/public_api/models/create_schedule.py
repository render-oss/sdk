from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.task_data_type_1 import TaskDataType1


T = TypeVar("T", bound="CreateSchedule")


@_attrs_define
class CreateSchedule:
    """
    Attributes:
        workflow_id (str): The ID of the workflow whose task or flow the schedule runs. Example:
            wfl-d0hp8fs9c44c73a6f1qg.
        task_name (str): The name of a task or flow in the workflow's current version. Each run uses the version that is
            current when it starts. Example: nightly-ingest.
        name (str): A label to tell schedules apart. At most 255 characters. Example: Nightly ingest.
        cron_expression (str): A standard five-field cron expression: minute, hour, day of month, month, and day of
            week. Evaluated in UTC. Example: 23 1 * * *.
        input_ (list[Any] | TaskDataType1): Input data for a task. Can be either an array (for positional arguments) or
            an object (for named parameters).
        description (str | Unset): At most 1000 characters.
    """

    workflow_id: str
    task_name: str
    name: str
    cron_expression: str
    input_: list[Any] | TaskDataType1
    description: str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        workflow_id = self.workflow_id

        task_name = self.task_name

        name = self.name

        cron_expression = self.cron_expression

        input_: dict[str, Any] | list[Any]
        if isinstance(self.input_, list):
            input_ = self.input_

        else:
            input_ = self.input_.to_dict()

        description = self.description

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "workflowId": workflow_id,
                "taskName": task_name,
                "name": name,
                "cronExpression": cron_expression,
                "input": input_,
            }
        )
        if description is not UNSET:
            field_dict["description"] = description

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.task_data_type_1 import TaskDataType1  # noqa: PLC0415

        d = dict(src_dict)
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

        description = d.pop("description", UNSET)

        create_schedule = cls(
            workflow_id=workflow_id,
            task_name=task_name,
            name=name,
            cron_expression=cron_expression,
            input_=input_,
            description=description,
        )

        create_schedule.additional_properties = d
        return create_schedule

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
