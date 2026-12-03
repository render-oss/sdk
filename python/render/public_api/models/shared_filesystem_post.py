from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="SharedFilesystemPOST")


@_attrs_define
class SharedFilesystemPOST:
    """
    Attributes:
        owner_id (str): The ID of the workspace to create the filesystem in. Example: tea-cph1rs3idesc73a2b2mg.
        name (str): Name of the filesystem, unique in the workspace. Use 1-63
            lowercase letters, digits, or hyphens, starting and ending with
            a letter or digit. If the workspace already has a filesystem
            with this name in the same region, the request returns it and
            changes nothing.
             Example: data.
    """

    owner_id: str
    name: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        owner_id = self.owner_id

        name = self.name

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "ownerId": owner_id,
                "name": name,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        owner_id = d.pop("ownerId")

        name = d.pop("name")

        shared_filesystem_post = cls(
            owner_id=owner_id,
            name=name,
        )

        shared_filesystem_post.additional_properties = d
        return shared_filesystem_post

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
