from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.database_role import DatabaseRole
from ..models.database_status import DatabaseStatus
from ..models.postgres_detail_suspended import PostgresDetailSuspended
from ..models.postgres_plans import PostgresPlans
from ..models.postgres_version import PostgresVersion
from ..models.region import Region
from ..models.suspender_type import SuspenderType
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.cidr_block_and_description import CidrBlockAndDescription
    from ..models.maintenance_run import MaintenanceRun
    from ..models.owner import Owner
    from ..models.postgres_parameter_overrides import PostgresParameterOverrides
    from ..models.read_replica import ReadReplica


T = TypeVar("T", bound="PostgresDetail")


@_attrs_define
class PostgresDetail:
    """
    Attributes:
        id (str):
        ip_allow_list (list[CidrBlockAndDescription]):
        created_at (datetime.datetime):
        updated_at (datetime.datetime):
        dashboard_url (str): The URL to view the Postgres instance in the Render Dashboard
        database_name (str):
        database_user (str):
        high_availability_enabled (bool):
        name (str):
        owner (Owner):
        plan (PostgresPlans):
        region (Region): Defaults to "oregon"
        read_replicas (list[ReadReplica]):
        role (DatabaseRole):
        status (DatabaseStatus):
        version (PostgresVersion): The PostgreSQL version
        suspended (PostgresDetailSuspended):
        suspenders (list[SuspenderType]):
        disk_autoscaling_enabled (bool):
        connection_pool (str): What connection pool to use (if any) out of 'pgbouncer' and 'none'
        expires_at (datetime.datetime | Unset): The time at which the database will be expire. Applies to free tier
            databases only.
        password_encryption (str | Unset): Configured default for future password changes. Existing role passwords may
            use a different format.
        environment_id (str | Unset):
        maintenance (MaintenanceRun | Unset):
        disk_size_gb (int | Unset):
        parameter_overrides (PostgresParameterOverrides | Unset):
        primary_postgres_id (str | Unset):
        minor_version (str | Unset):
    """

    id: str
    ip_allow_list: list[CidrBlockAndDescription]
    created_at: datetime.datetime
    updated_at: datetime.datetime
    dashboard_url: str
    database_name: str
    database_user: str
    high_availability_enabled: bool
    name: str
    owner: Owner
    plan: PostgresPlans
    region: Region
    read_replicas: list[ReadReplica]
    role: DatabaseRole
    status: DatabaseStatus
    version: PostgresVersion
    suspended: PostgresDetailSuspended
    suspenders: list[SuspenderType]
    disk_autoscaling_enabled: bool
    connection_pool: str
    expires_at: datetime.datetime | Unset = UNSET
    password_encryption: str | Unset = UNSET
    environment_id: str | Unset = UNSET
    maintenance: MaintenanceRun | Unset = UNSET
    disk_size_gb: int | Unset = UNSET
    parameter_overrides: PostgresParameterOverrides | Unset = UNSET
    primary_postgres_id: str | Unset = UNSET
    minor_version: str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        ip_allow_list = []
        for ip_allow_list_item_data in self.ip_allow_list:
            ip_allow_list_item = ip_allow_list_item_data.to_dict()
            ip_allow_list.append(ip_allow_list_item)

        created_at = self.created_at.isoformat()

        updated_at = self.updated_at.isoformat()

        dashboard_url = self.dashboard_url

        database_name = self.database_name

        database_user = self.database_user

        high_availability_enabled = self.high_availability_enabled

        name = self.name

        owner = self.owner.to_dict()

        plan = self.plan.value

        region = self.region.value

        read_replicas = []
        for componentsschemasread_replicas_item_data in self.read_replicas:
            componentsschemasread_replicas_item = componentsschemasread_replicas_item_data.to_dict()
            read_replicas.append(componentsschemasread_replicas_item)

        role = self.role.value

        status = self.status.value

        version = self.version.value

        suspended = self.suspended.value

        suspenders = []
        for suspenders_item_data in self.suspenders:
            suspenders_item = suspenders_item_data.value
            suspenders.append(suspenders_item)

        disk_autoscaling_enabled = self.disk_autoscaling_enabled

        connection_pool = self.connection_pool

        expires_at: str | Unset = UNSET
        if not isinstance(self.expires_at, Unset):
            expires_at = self.expires_at.isoformat()

        password_encryption = self.password_encryption

        environment_id = self.environment_id

        maintenance: dict[str, Any] | Unset = UNSET
        if not isinstance(self.maintenance, Unset):
            maintenance = self.maintenance.to_dict()

        disk_size_gb = self.disk_size_gb

        parameter_overrides: dict[str, Any] | Unset = UNSET
        if not isinstance(self.parameter_overrides, Unset):
            parameter_overrides = self.parameter_overrides.to_dict()

        primary_postgres_id = self.primary_postgres_id

        minor_version = self.minor_version

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "ipAllowList": ip_allow_list,
                "createdAt": created_at,
                "updatedAt": updated_at,
                "dashboardUrl": dashboard_url,
                "databaseName": database_name,
                "databaseUser": database_user,
                "highAvailabilityEnabled": high_availability_enabled,
                "name": name,
                "owner": owner,
                "plan": plan,
                "region": region,
                "readReplicas": read_replicas,
                "role": role,
                "status": status,
                "version": version,
                "suspended": suspended,
                "suspenders": suspenders,
                "diskAutoscalingEnabled": disk_autoscaling_enabled,
                "connectionPool": connection_pool,
            }
        )
        if expires_at is not UNSET:
            field_dict["expiresAt"] = expires_at
        if password_encryption is not UNSET:
            field_dict["passwordEncryption"] = password_encryption
        if environment_id is not UNSET:
            field_dict["environmentId"] = environment_id
        if maintenance is not UNSET:
            field_dict["maintenance"] = maintenance
        if disk_size_gb is not UNSET:
            field_dict["diskSizeGB"] = disk_size_gb
        if parameter_overrides is not UNSET:
            field_dict["parameterOverrides"] = parameter_overrides
        if primary_postgres_id is not UNSET:
            field_dict["primaryPostgresID"] = primary_postgres_id
        if minor_version is not UNSET:
            field_dict["minorVersion"] = minor_version

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.cidr_block_and_description import CidrBlockAndDescription  # noqa: PLC0415
        from ..models.maintenance_run import MaintenanceRun  # noqa: PLC0415
        from ..models.owner import Owner  # noqa: PLC0415
        from ..models.postgres_parameter_overrides import PostgresParameterOverrides  # noqa: PLC0415
        from ..models.read_replica import ReadReplica  # noqa: PLC0415

        d = dict(src_dict)
        id = d.pop("id")

        ip_allow_list = []
        _ip_allow_list = d.pop("ipAllowList")
        for ip_allow_list_item_data in _ip_allow_list:
            ip_allow_list_item = CidrBlockAndDescription.from_dict(ip_allow_list_item_data)

            ip_allow_list.append(ip_allow_list_item)

        created_at = datetime.datetime.fromisoformat(d.pop("createdAt"))

        updated_at = datetime.datetime.fromisoformat(d.pop("updatedAt"))

        dashboard_url = d.pop("dashboardUrl")

        database_name = d.pop("databaseName")

        database_user = d.pop("databaseUser")

        high_availability_enabled = d.pop("highAvailabilityEnabled")

        name = d.pop("name")

        owner = Owner.from_dict(d.pop("owner"))

        plan = PostgresPlans(d.pop("plan"))

        region = Region(d.pop("region"))

        read_replicas = []
        _read_replicas = d.pop("readReplicas")
        for componentsschemasread_replicas_item_data in _read_replicas:
            componentsschemasread_replicas_item = ReadReplica.from_dict(componentsschemasread_replicas_item_data)

            read_replicas.append(componentsschemasread_replicas_item)

        role = DatabaseRole(d.pop("role"))

        status = DatabaseStatus(d.pop("status"))

        version = PostgresVersion(d.pop("version"))

        suspended = PostgresDetailSuspended(d.pop("suspended"))

        suspenders = []
        _suspenders = d.pop("suspenders")
        for suspenders_item_data in _suspenders:
            suspenders_item = SuspenderType(suspenders_item_data)

            suspenders.append(suspenders_item)

        disk_autoscaling_enabled = d.pop("diskAutoscalingEnabled")

        connection_pool = d.pop("connectionPool")

        _expires_at = d.pop("expiresAt", UNSET)
        expires_at: datetime.datetime | Unset
        if isinstance(_expires_at, Unset):
            expires_at = UNSET
        else:
            expires_at = datetime.datetime.fromisoformat(_expires_at)

        password_encryption = d.pop("passwordEncryption", UNSET)

        environment_id = d.pop("environmentId", UNSET)

        _maintenance = d.pop("maintenance", UNSET)
        maintenance: MaintenanceRun | Unset
        if isinstance(_maintenance, Unset):
            maintenance = UNSET
        else:
            maintenance = MaintenanceRun.from_dict(_maintenance)

        disk_size_gb = d.pop("diskSizeGB", UNSET)

        _parameter_overrides = d.pop("parameterOverrides", UNSET)
        parameter_overrides: PostgresParameterOverrides | Unset
        if isinstance(_parameter_overrides, Unset):
            parameter_overrides = UNSET
        else:
            parameter_overrides = PostgresParameterOverrides.from_dict(_parameter_overrides)

        primary_postgres_id = d.pop("primaryPostgresID", UNSET)

        minor_version = d.pop("minorVersion", UNSET)

        postgres_detail = cls(
            id=id,
            ip_allow_list=ip_allow_list,
            created_at=created_at,
            updated_at=updated_at,
            dashboard_url=dashboard_url,
            database_name=database_name,
            database_user=database_user,
            high_availability_enabled=high_availability_enabled,
            name=name,
            owner=owner,
            plan=plan,
            region=region,
            read_replicas=read_replicas,
            role=role,
            status=status,
            version=version,
            suspended=suspended,
            suspenders=suspenders,
            disk_autoscaling_enabled=disk_autoscaling_enabled,
            connection_pool=connection_pool,
            expires_at=expires_at,
            password_encryption=password_encryption,
            environment_id=environment_id,
            maintenance=maintenance,
            disk_size_gb=disk_size_gb,
            parameter_overrides=parameter_overrides,
            primary_postgres_id=primary_postgres_id,
            minor_version=minor_version,
        )

        postgres_detail.additional_properties = d
        return postgres_detail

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
