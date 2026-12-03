from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.workflow_version_status import WorkflowVersionStatus
from ..types import UNSET, Unset

T = TypeVar("T", bound="WorkflowVersion")


@_attrs_define
class WorkflowVersion:
    """
    Attributes:
        id (str):
        workflow_id (str):
        name (str):
        created_at (datetime.datetime):
        status (WorkflowVersionStatus):
        commit_id (str | Unset): The full Git commit ID used to build this workflow version. Omitted for image-backed
            versions.
    """

    id: str
    workflow_id: str
    name: str
    created_at: datetime.datetime
    status: WorkflowVersionStatus
    commit_id: str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        workflow_id = self.workflow_id

        name = self.name

        created_at = self.created_at.isoformat()

        status = self.status.value

        commit_id = self.commit_id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "workflowId": workflow_id,
                "name": name,
                "createdAt": created_at,
                "status": status,
            }
        )
        if commit_id is not UNSET:
            field_dict["commitId"] = commit_id

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        workflow_id = d.pop("workflowId")

        name = d.pop("name")

        created_at = datetime.datetime.fromisoformat(d.pop("createdAt"))

        status = WorkflowVersionStatus(d.pop("status"))

        commit_id = d.pop("commitId", UNSET)

        workflow_version = cls(
            id=id,
            workflow_id=workflow_id,
            name=name,
            created_at=created_at,
            status=status,
            commit_id=commit_id,
        )

        workflow_version.additional_properties = d
        return workflow_version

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
