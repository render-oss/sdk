from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.task_data_type_1 import TaskDataType1


T = TypeVar("T", bound="UpdateSchedule")


@_attrs_define
class UpdateSchedule:
    """The fields to change. Fields you leave out stay as they are.

    Attributes:
        task_name (str | Unset): The name of a task or flow in the workflow's current version. The schedule's input must
            be valid for it. Example: nightly-ingest.
        name (str | Unset): A label to tell schedules apart. At most 255 characters. Example: Nightly ingest.
        description (str | Unset): At most 1000 characters. Send an empty string to clear it.
        cron_expression (str | Unset): A standard five-field cron expression: minute, hour, day of month, month, and day
            of week. Evaluated in UTC. Example: 23 1 * * *.
        input_ (list[Any] | TaskDataType1 | Unset): Input data for a task. Can be either an array (for positional
            arguments) or an object (for named parameters).
    """

    task_name: str | Unset = UNSET
    name: str | Unset = UNSET
    description: str | Unset = UNSET
    cron_expression: str | Unset = UNSET
    input_: list[Any] | TaskDataType1 | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        task_name = self.task_name

        name = self.name

        description = self.description

        cron_expression = self.cron_expression

        input_: dict[str, Any] | list[Any] | Unset
        if isinstance(self.input_, Unset):
            input_ = UNSET
        elif isinstance(self.input_, list):
            input_ = self.input_

        else:
            input_ = self.input_.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if task_name is not UNSET:
            field_dict["taskName"] = task_name
        if name is not UNSET:
            field_dict["name"] = name
        if description is not UNSET:
            field_dict["description"] = description
        if cron_expression is not UNSET:
            field_dict["cronExpression"] = cron_expression
        if input_ is not UNSET:
            field_dict["input"] = input_

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.task_data_type_1 import TaskDataType1  # noqa: PLC0415

        d = dict(src_dict)
        task_name = d.pop("taskName", UNSET)

        name = d.pop("name", UNSET)

        description = d.pop("description", UNSET)

        cron_expression = d.pop("cronExpression", UNSET)

        def _parse_input_(data: object) -> list[Any] | TaskDataType1 | Unset:
            if isinstance(data, Unset):
                return data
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

        input_ = _parse_input_(d.pop("input", UNSET))

        update_schedule = cls(
            task_name=task_name,
            name=name,
            description=description,
            cron_expression=cron_expression,
            input_=input_,
        )

        update_schedule.additional_properties = d
        return update_schedule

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
