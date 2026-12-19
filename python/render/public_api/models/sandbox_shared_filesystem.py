from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="SandboxSharedFilesystem")


@_attrs_define
class SandboxSharedFilesystem:
    """A shared filesystem mounted in a sandbox.

    Attributes:
        name (str): The name of the shared filesystem in the workspace, up to 63 characters. The first sandbox to use a
            name creates the filesystem. Other sandboxes in the workspace that use the same name share that filesystem.
             Example: data.
        mount_path (str): Absolute path in the sandbox where the filesystem is mounted. Must not be `/` or inside a
            system directory such as `/proc`, `/etc`, or `/usr`.
             Example: /data.
        read_only (bool | Unset): Whether the sandbox can only read the filesystem. Writes to a read-only mount fail.
            Other sandboxes can still mount the same filesystem read-write. Defaults to false.
    """

    name: str
    mount_path: str
    read_only: bool | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        name = self.name

        mount_path = self.mount_path

        read_only = self.read_only

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "name": name,
                "mountPath": mount_path,
            }
        )
        if read_only is not UNSET:
            field_dict["readOnly"] = read_only

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        name = d.pop("name")

        mount_path = d.pop("mountPath")

        read_only = d.pop("readOnly", UNSET)

        sandbox_shared_filesystem = cls(
            name=name,
            mount_path=mount_path,
            read_only=read_only,
        )

        sandbox_shared_filesystem.additional_properties = d
        return sandbox_shared_filesystem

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
