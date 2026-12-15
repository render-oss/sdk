from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="ServiceInstance")


@_attrs_define
class ServiceInstance:
    """
    Attributes:
        id (str):
        created_at (datetime.datetime):
        status (str | Unset): The instance's state. One of `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED` or `UNKNOWN`.
            Example: RUNNING.
        ready (bool | Unset): Whether the instance is passing its readiness checks.
    """

    id: str
    created_at: datetime.datetime
    status: str | Unset = UNSET
    ready: bool | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        created_at = self.created_at.isoformat()

        status = self.status

        ready = self.ready

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "createdAt": created_at,
            }
        )
        if status is not UNSET:
            field_dict["status"] = status
        if ready is not UNSET:
            field_dict["ready"] = ready

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        created_at = datetime.datetime.fromisoformat(d.pop("createdAt"))

        status = d.pop("status", UNSET)

        ready = d.pop("ready", UNSET)

        service_instance = cls(
            id=id,
            created_at=created_at,
            status=status,
            ready=ready,
        )

        service_instance.additional_properties = d
        return service_instance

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
