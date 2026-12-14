from http import HTTPStatus
from typing import Any

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.sandbox_status import SandboxStatus
from ...models.sandbox_with_cursor import SandboxWithCursor
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    owner_id: str,
    sandbox_group_id: str | Unset = UNSET,
    name: str | Unset = UNSET,
    cursor: str | Unset = UNSET,
    limit: int | Unset = 20,
    status: list[SandboxStatus] | Unset = UNSET,
) -> dict[str, Any]:
    params: dict[str, Any] = {}

    params["ownerId"] = owner_id

    params["sandboxGroupId"] = sandbox_group_id

    params["name"] = name

    params["cursor"] = cursor

    params["limit"] = limit

    json_status: list[str] | Unset = UNSET
    if not isinstance(status, Unset):
        json_status = []
        for status_item_data in status:
            status_item = status_item_data.value
            json_status.append(status_item)

    params["status"] = json_status

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/sandboxes",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Error | list[SandboxWithCursor] | None:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in _response_200:
            response_200_item = SandboxWithCursor.from_dict(response_200_item_data)

            response_200.append(response_200_item)

        return response_200

    if response.status_code == 400:
        response_400 = Error.from_dict(response.json())

        return response_400

    if response.status_code == 401:
        response_401 = Error.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = Error.from_dict(response.json())

        return response_403

    if response.status_code == 404:
        response_404 = Error.from_dict(response.json())

        return response_404

    if response.status_code == 429:
        response_429 = Error.from_dict(response.json())

        return response_429

    if response.status_code == 500:
        response_500 = Error.from_dict(response.json())

        return response_500

    if response.status_code == 503:
        response_503 = Error.from_dict(response.json())

        return response_503

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[Error | list[SandboxWithCursor]]:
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
    owner_id: str,
    sandbox_group_id: str | Unset = UNSET,
    name: str | Unset = UNSET,
    cursor: str | Unset = UNSET,
    limit: int | Unset = 20,
    status: list[SandboxStatus] | Unset = UNSET,
) -> Response[Error | list[SandboxWithCursor]]:
    """List sandboxes

     List sandboxes in a workspace. Each request must specify one workspace. Sandboxes run in the region
    of their sandbox group.

    Args:
        owner_id (str):
        sandbox_group_id (str | Unset): The ID of the sandbox group. Example: sbg-
            cph1rs3idesc73a2b2mg.
        name (str | Unset):
        cursor (str | Unset):
        limit (int | Unset): Defaults to 20 Default: 20.
        status (list[SandboxStatus] | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | list[SandboxWithCursor]]
    """

    kwargs = _get_kwargs(
        owner_id=owner_id,
        sandbox_group_id=sandbox_group_id,
        name=name,
        cursor=cursor,
        limit=limit,
        status=status,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient | Client,
    owner_id: str,
    sandbox_group_id: str | Unset = UNSET,
    name: str | Unset = UNSET,
    cursor: str | Unset = UNSET,
    limit: int | Unset = 20,
    status: list[SandboxStatus] | Unset = UNSET,
) -> Error | list[SandboxWithCursor] | None:
    """List sandboxes

     List sandboxes in a workspace. Each request must specify one workspace. Sandboxes run in the region
    of their sandbox group.

    Args:
        owner_id (str):
        sandbox_group_id (str | Unset): The ID of the sandbox group. Example: sbg-
            cph1rs3idesc73a2b2mg.
        name (str | Unset):
        cursor (str | Unset):
        limit (int | Unset): Defaults to 20 Default: 20.
        status (list[SandboxStatus] | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | list[SandboxWithCursor]
    """

    return sync_detailed(
        client=client,
        owner_id=owner_id,
        sandbox_group_id=sandbox_group_id,
        name=name,
        cursor=cursor,
        limit=limit,
        status=status,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient | Client,
    owner_id: str,
    sandbox_group_id: str | Unset = UNSET,
    name: str | Unset = UNSET,
    cursor: str | Unset = UNSET,
    limit: int | Unset = 20,
    status: list[SandboxStatus] | Unset = UNSET,
) -> Response[Error | list[SandboxWithCursor]]:
    """List sandboxes

     List sandboxes in a workspace. Each request must specify one workspace. Sandboxes run in the region
    of their sandbox group.

    Args:
        owner_id (str):
        sandbox_group_id (str | Unset): The ID of the sandbox group. Example: sbg-
            cph1rs3idesc73a2b2mg.
        name (str | Unset):
        cursor (str | Unset):
        limit (int | Unset): Defaults to 20 Default: 20.
        status (list[SandboxStatus] | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | list[SandboxWithCursor]]
    """

    kwargs = _get_kwargs(
        owner_id=owner_id,
        sandbox_group_id=sandbox_group_id,
        name=name,
        cursor=cursor,
        limit=limit,
        status=status,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient | Client,
    owner_id: str,
    sandbox_group_id: str | Unset = UNSET,
    name: str | Unset = UNSET,
    cursor: str | Unset = UNSET,
    limit: int | Unset = 20,
    status: list[SandboxStatus] | Unset = UNSET,
) -> Error | list[SandboxWithCursor] | None:
    """List sandboxes

     List sandboxes in a workspace. Each request must specify one workspace. Sandboxes run in the region
    of their sandbox group.

    Args:
        owner_id (str):
        sandbox_group_id (str | Unset): The ID of the sandbox group. Example: sbg-
            cph1rs3idesc73a2b2mg.
        name (str | Unset):
        cursor (str | Unset):
        limit (int | Unset): Defaults to 20 Default: 20.
        status (list[SandboxStatus] | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | list[SandboxWithCursor]
    """

    return (
        await asyncio_detailed(
            client=client,
            owner_id=owner_id,
            sandbox_group_id=sandbox_group_id,
            name=name,
            cursor=cursor,
            limit=limit,
            status=status,
        )
    ).parsed
