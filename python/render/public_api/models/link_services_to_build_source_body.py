from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.build_deploy_input import BuildDeployInput


T = TypeVar("T", bound="LinkServicesToBuildSourceBody")


@_attrs_define
class LinkServicesToBuildSourceBody:
    """
    Attributes:
        service_ids (list[str]): IDs of the services to link. You must be authorized to update each service.
        deploy (BuildDeployInput | Unset):
    """

    service_ids: list[str]
    deploy: BuildDeployInput | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        service_ids = self.service_ids

        deploy: dict[str, Any] | Unset = UNSET
        if not isinstance(self.deploy, Unset):
            deploy = self.deploy.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "serviceIds": service_ids,
            }
        )
        if deploy is not UNSET:
            field_dict["deploy"] = deploy

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.build_deploy_input import BuildDeployInput  # noqa: PLC0415

        d = dict(src_dict)
        service_ids = cast(list[str], d.pop("serviceIds"))

        _deploy = d.pop("deploy", UNSET)
        deploy: BuildDeployInput | Unset
        if isinstance(_deploy, Unset):
            deploy = UNSET
        else:
            deploy = BuildDeployInput.from_dict(_deploy)

        link_services_to_build_source_body = cls(
            service_ids=service_ids,
            deploy=deploy,
        )

        link_services_to_build_source_body.additional_properties = d
        return link_services_to_build_source_body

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
