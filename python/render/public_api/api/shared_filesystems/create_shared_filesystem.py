from http import HTTPStatus
from typing import Any

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.shared_filesystem import SharedFilesystem
from ...models.shared_filesystem_post import SharedFilesystemPOST
from ...types import Response


def _get_kwargs(
    *,
    body: SharedFilesystemPOST,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/shared-filesystems",
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Error | SharedFilesystem | None:
    if response.status_code == 200:
        response_200 = SharedFilesystem.from_dict(response.json())

        return response_200

    if response.status_code == 201:
        response_201 = SharedFilesystem.from_dict(response.json())

        return response_201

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

    if response.status_code == 409:
        response_409 = Error.from_dict(response.json())

        return response_409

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
) -> Response[Error | SharedFilesystem]:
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
    body: SharedFilesystemPOST,
) -> Response[Error | SharedFilesystem]:
    """Create shared filesystem

     Create a shared filesystem in a workspace. The filesystem is placed in
    the region where the workspace's sandboxes run by default.

    Creating is idempotent. If the workspace already has a filesystem with
    the given name in that region, the request returns it with status 200
    and changes nothing. If the filesystem is in a different region, the
    request fails with status 409.

    Args:
        body (SharedFilesystemPOST):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | SharedFilesystem]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient | Client,
    body: SharedFilesystemPOST,
) -> Error | SharedFilesystem | None:
    """Create shared filesystem

     Create a shared filesystem in a workspace. The filesystem is placed in
    the region where the workspace's sandboxes run by default.

    Creating is idempotent. If the workspace already has a filesystem with
    the given name in that region, the request returns it with status 200
    and changes nothing. If the filesystem is in a different region, the
    request fails with status 409.

    Args:
        body (SharedFilesystemPOST):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | SharedFilesystem
    """

    return sync_detailed(
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient | Client,
    body: SharedFilesystemPOST,
) -> Response[Error | SharedFilesystem]:
    """Create shared filesystem

     Create a shared filesystem in a workspace. The filesystem is placed in
    the region where the workspace's sandboxes run by default.

    Creating is idempotent. If the workspace already has a filesystem with
    the given name in that region, the request returns it with status 200
    and changes nothing. If the filesystem is in a different region, the
    request fails with status 409.

    Args:
        body (SharedFilesystemPOST):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | SharedFilesystem]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient | Client,
    body: SharedFilesystemPOST,
) -> Error | SharedFilesystem | None:
    """Create shared filesystem

     Create a shared filesystem in a workspace. The filesystem is placed in
    the region where the workspace's sandboxes run by default.

    Creating is idempotent. If the workspace already has a filesystem with
    the given name in that region, the request returns it with status 200
    and changes nothing. If the filesystem is in a different region, the
    request fails with status 409.

    Args:
        body (SharedFilesystemPOST):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | SharedFilesystem
    """

    return (
        await asyncio_detailed(
            client=client,
            body=body,
        )
    ).parsed
