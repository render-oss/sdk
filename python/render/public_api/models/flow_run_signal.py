from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="FlowRunSignal")


@_attrs_define
class FlowRunSignal:
    """
    Attributes:
        flow_run_id (str):  Example: frn-d0hp8fs9c44c73a6f1qg.
        channel_name (str):  Example: approval.
        id (str): The ID of the delivered signal. Example: 019a7c1e-6f2b-7c3d-9a41-2f6c8e0b5d17.
    """

    flow_run_id: str
    channel_name: str
    id: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        flow_run_id = self.flow_run_id

        channel_name = self.channel_name

        id = self.id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "flowRunId": flow_run_id,
                "channelName": channel_name,
                "id": id,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        flow_run_id = d.pop("flowRunId")

        channel_name = d.pop("channelName")

        id = d.pop("id")

        flow_run_signal = cls(
            flow_run_id=flow_run_id,
            channel_name=channel_name,
            id=id,
        )

        flow_run_signal.additional_properties = d
        return flow_run_signal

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
