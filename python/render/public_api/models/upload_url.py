from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="UploadUrl")


@_attrs_define
class UploadUrl:
    """
    Attributes:
        upload_url (str): Where to `PUT` the gzipped tarball. The URL is a credential, and it works once. Example:
            https://code.render.com/tea-cph1rs3idesc73a2b2mg/bookmarks/source?token=<token>.
        upload_id (str): The ID in the `Render-Upload-Id` trailer of the commit that the upload makes Example:
            0123456789abcdef0123456789abcdef.
        expires_at (datetime.datetime):
    """

    upload_url: str
    upload_id: str
    expires_at: datetime.datetime
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        upload_url = self.upload_url

        upload_id = self.upload_id

        expires_at = self.expires_at.isoformat()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "uploadUrl": upload_url,
                "uploadId": upload_id,
                "expiresAt": expires_at,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        upload_url = d.pop("uploadUrl")

        upload_id = d.pop("uploadId")

        expires_at = datetime.datetime.fromisoformat(d.pop("expiresAt"))

        upload_url = cls(
            upload_url=upload_url,
            upload_id=upload_id,
            expires_at=expires_at,
        )

        upload_url.additional_properties = d
        return upload_url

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
