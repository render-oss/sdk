from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.build_skipped_service_reason import BuildSkippedServiceReason
from ..models.build_source_service_link_status import BuildSourceServiceLinkStatus
from ..types import UNSET, Unset

T = TypeVar("T", bound="BuildSourceServiceLinkResult")


@_attrs_define
class BuildSourceServiceLinkResult:
    """
    Attributes:
        service_id (str):
        status (BuildSourceServiceLinkStatus): What happened to the service:

            - `linked`: the service is linked. `deployId` is set when the link started a deploy.
            - `linked_deploy_queued`: the service is linked, and its deploy waits in the service's queue behind one in
            progress. `deployId` is absent.
            - `linked_deploy_not_started`: the service is linked, but the deploy it was to get didn't start. `error` says
            why, and `deploySkippedReason` is set when Render skipped the deploy, such as for a suspended service.
            - `not_linked`: the service isn't linked. `error` says why.
        deploy_id (str | Unset): The deploy the link started. Absent when it started none, or when `status` is
            `linked_deploy_queued`.
        deploy_skipped_reason (BuildSkippedServiceReason | Unset): Why the service did not get a deploy:

            - `suspended`: the service is suspended.
            - `deploys_shut_off`: Render has temporarily paused deploys for the service's plan tier.
        error (str | Unset): Why the service is `not_linked`, or why its deploy didn't start. Absent when `linked` or
            `linked_deploy_queued`.
    """

    service_id: str
    status: BuildSourceServiceLinkStatus
    deploy_id: str | Unset = UNSET
    deploy_skipped_reason: BuildSkippedServiceReason | Unset = UNSET
    error: str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        service_id = self.service_id

        status = self.status.value

        deploy_id = self.deploy_id

        deploy_skipped_reason: str | Unset = UNSET
        if not isinstance(self.deploy_skipped_reason, Unset):
            deploy_skipped_reason = self.deploy_skipped_reason.value

        error = self.error

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "serviceId": service_id,
                "status": status,
            }
        )
        if deploy_id is not UNSET:
            field_dict["deployId"] = deploy_id
        if deploy_skipped_reason is not UNSET:
            field_dict["deploySkippedReason"] = deploy_skipped_reason
        if error is not UNSET:
            field_dict["error"] = error

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        service_id = d.pop("serviceId")

        status = BuildSourceServiceLinkStatus(d.pop("status"))

        deploy_id = d.pop("deployId", UNSET)

        _deploy_skipped_reason = d.pop("deploySkippedReason", UNSET)
        deploy_skipped_reason: BuildSkippedServiceReason | Unset
        if isinstance(_deploy_skipped_reason, Unset):
            deploy_skipped_reason = UNSET
        else:
            deploy_skipped_reason = BuildSkippedServiceReason(_deploy_skipped_reason)

        error = d.pop("error", UNSET)

        build_source_service_link_result = cls(
            service_id=service_id,
            status=status,
            deploy_id=deploy_id,
            deploy_skipped_reason=deploy_skipped_reason,
            error=error,
        )

        build_source_service_link_result.additional_properties = d
        return build_source_service_link_result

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
