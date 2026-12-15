import datetime
from http import HTTPStatus
from typing import Any

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.time_series import TimeSeries
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    start_time: datetime.datetime | Unset = UNSET,
    end_time: datetime.datetime | Unset = UNSET,
    resolution_seconds: float | Unset = 60.0,
    resource: str | Unset = UNSET,
) -> dict[str, Any]:
    params: dict[str, Any] = {}

    json_start_time: str | Unset = UNSET
    if not isinstance(start_time, Unset):
        json_start_time = start_time.isoformat()
    params["startTime"] = json_start_time

    json_end_time: str | Unset = UNSET
    if not isinstance(end_time, Unset):
        json_end_time = end_time.isoformat()
    params["endTime"] = json_end_time

    params["resolutionSeconds"] = resolution_seconds

    params["resource"] = resource

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/metrics/postgres-replication-slot-lag",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Error | list[TimeSeries] | None:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for componentsschemastime_series_collection_item_data in _response_200:
            componentsschemastime_series_collection_item = TimeSeries.from_dict(
                componentsschemastime_series_collection_item_data
            )

            response_200.append(componentsschemastime_series_collection_item)

        return response_200

    if response.status_code == 400:
        response_400 = Error.from_dict(response.json())

        return response_400

    if response.status_code == 429:
        response_429 = Error.from_dict(response.json())

        return response_429

    if response.status_code == 500:
        response_500 = Error.from_dict(response.json())

        return response_500

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[Error | list[TimeSeries]]:
    try:
        parsed = _parse_response(client=client, response=response)
    except (KeyError, TypeError, ValueError):
        # An edge proxy can send an error with a body that is not the documented
        # JSON, such as plain text or HTML. Keep the status and the headers, as
        # for an undocumented status.
        if not response.is_error:
            raise
        parsed = None
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=parsed,
    )


def sync_detailed(
    *,
    client: AuthenticatedClient | Client,
    start_time: datetime.datetime | Unset = UNSET,
    end_time: datetime.datetime | Unset = UNSET,
    resolution_seconds: float | Unset = 60.0,
    resource: str | Unset = UNSET,
) -> Response[Error | list[TimeSeries]]:
    """Get logical replication slot lag

     Get the bytes of write-ahead log (WAL) that each logical replication
    slot's client has not yet confirmed, for one Postgres database. A
    growing value means the client (for example, a change data capture
    tool) is falling behind or disconnected. Postgres keeps the WAL a slot
    still needs on disk, so a lagging slot grows disk usage.

    A slot that Postgres has invalidated, for example after it kept more
    WAL than Postgres allows, keeps reporting lag but holds no disk, and
    its client cannot resume from it. Such a slot has no values in
    `/metrics/postgres-replication-slot-retained-wal`.

    Returns one time series per slot, labeled `slotName`, in `bytes`.
    Temporary slots that Postgres creates to copy tables for a new
    subscription are not included. Query one Postgres ID at a time.

    Args:
        start_time (datetime.datetime | Unset):  Example: 2021-06-17T08:15:30Z.
        end_time (datetime.datetime | Unset):  Example: 2021-06-17T08:30:30Z.
        resolution_seconds (float | Unset):  Default: 60.0. Example: 60.
        resource (str | Unset):  Example: dpg-xxxxx.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | list[TimeSeries]]
    """

    kwargs = _get_kwargs(
        start_time=start_time,
        end_time=end_time,
        resolution_seconds=resolution_seconds,
        resource=resource,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient | Client,
    start_time: datetime.datetime | Unset = UNSET,
    end_time: datetime.datetime | Unset = UNSET,
    resolution_seconds: float | Unset = 60.0,
    resource: str | Unset = UNSET,
) -> Error | list[TimeSeries] | None:
    """Get logical replication slot lag

     Get the bytes of write-ahead log (WAL) that each logical replication
    slot's client has not yet confirmed, for one Postgres database. A
    growing value means the client (for example, a change data capture
    tool) is falling behind or disconnected. Postgres keeps the WAL a slot
    still needs on disk, so a lagging slot grows disk usage.

    A slot that Postgres has invalidated, for example after it kept more
    WAL than Postgres allows, keeps reporting lag but holds no disk, and
    its client cannot resume from it. Such a slot has no values in
    `/metrics/postgres-replication-slot-retained-wal`.

    Returns one time series per slot, labeled `slotName`, in `bytes`.
    Temporary slots that Postgres creates to copy tables for a new
    subscription are not included. Query one Postgres ID at a time.

    Args:
        start_time (datetime.datetime | Unset):  Example: 2021-06-17T08:15:30Z.
        end_time (datetime.datetime | Unset):  Example: 2021-06-17T08:30:30Z.
        resolution_seconds (float | Unset):  Default: 60.0. Example: 60.
        resource (str | Unset):  Example: dpg-xxxxx.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | list[TimeSeries]
    """

    return sync_detailed(
        client=client,
        start_time=start_time,
        end_time=end_time,
        resolution_seconds=resolution_seconds,
        resource=resource,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient | Client,
    start_time: datetime.datetime | Unset = UNSET,
    end_time: datetime.datetime | Unset = UNSET,
    resolution_seconds: float | Unset = 60.0,
    resource: str | Unset = UNSET,
) -> Response[Error | list[TimeSeries]]:
    """Get logical replication slot lag

     Get the bytes of write-ahead log (WAL) that each logical replication
    slot's client has not yet confirmed, for one Postgres database. A
    growing value means the client (for example, a change data capture
    tool) is falling behind or disconnected. Postgres keeps the WAL a slot
    still needs on disk, so a lagging slot grows disk usage.

    A slot that Postgres has invalidated, for example after it kept more
    WAL than Postgres allows, keeps reporting lag but holds no disk, and
    its client cannot resume from it. Such a slot has no values in
    `/metrics/postgres-replication-slot-retained-wal`.

    Returns one time series per slot, labeled `slotName`, in `bytes`.
    Temporary slots that Postgres creates to copy tables for a new
    subscription are not included. Query one Postgres ID at a time.

    Args:
        start_time (datetime.datetime | Unset):  Example: 2021-06-17T08:15:30Z.
        end_time (datetime.datetime | Unset):  Example: 2021-06-17T08:30:30Z.
        resolution_seconds (float | Unset):  Default: 60.0. Example: 60.
        resource (str | Unset):  Example: dpg-xxxxx.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | list[TimeSeries]]
    """

    kwargs = _get_kwargs(
        start_time=start_time,
        end_time=end_time,
        resolution_seconds=resolution_seconds,
        resource=resource,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient | Client,
    start_time: datetime.datetime | Unset = UNSET,
    end_time: datetime.datetime | Unset = UNSET,
    resolution_seconds: float | Unset = 60.0,
    resource: str | Unset = UNSET,
) -> Error | list[TimeSeries] | None:
    """Get logical replication slot lag

     Get the bytes of write-ahead log (WAL) that each logical replication
    slot's client has not yet confirmed, for one Postgres database. A
    growing value means the client (for example, a change data capture
    tool) is falling behind or disconnected. Postgres keeps the WAL a slot
    still needs on disk, so a lagging slot grows disk usage.

    A slot that Postgres has invalidated, for example after it kept more
    WAL than Postgres allows, keeps reporting lag but holds no disk, and
    its client cannot resume from it. Such a slot has no values in
    `/metrics/postgres-replication-slot-retained-wal`.

    Returns one time series per slot, labeled `slotName`, in `bytes`.
    Temporary slots that Postgres creates to copy tables for a new
    subscription are not included. Query one Postgres ID at a time.

    Args:
        start_time (datetime.datetime | Unset):  Example: 2021-06-17T08:15:30Z.
        end_time (datetime.datetime | Unset):  Example: 2021-06-17T08:30:30Z.
        resolution_seconds (float | Unset):  Default: 60.0. Example: 60.
        resource (str | Unset):  Example: dpg-xxxxx.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | list[TimeSeries]
    """

    return (
        await asyncio_detailed(
            client=client,
            start_time=start_time,
            end_time=end_time,
            resolution_seconds=resolution_seconds,
            resource=resource,
        )
    ).parsed
