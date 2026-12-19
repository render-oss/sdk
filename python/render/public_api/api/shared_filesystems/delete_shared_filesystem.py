from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...types import Response


def _get_kwargs(
    shared_filesystem_id: str,
) -> dict[str, Any]:
    _kwargs: dict[str, Any] = {
        "method": "delete",
        "url": "/shared-filesystems/{shared_filesystem_id}".format(
            shared_filesystem_id=quote(str(shared_filesystem_id), safe=""),
        ),
    }

    return _kwargs


def _parse_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Any | Error | None:
    if response.status_code == 204:
        response_204 = cast(Any, None)
        return response_204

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


def _build_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Response[Any | Error]:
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
    shared_filesystem_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[Any | Error]:
    """Delete shared filesystem

     Delete a shared filesystem and all of its data. The filesystem no
    longer appears in lists, and its name can be used again right away;
    a sandbox that mounts the name afterwards gets a new, empty
    filesystem. The data is removed in the background a few minutes
    later and cannot be recovered.

    Runtime snapshots of sandboxes that mounted the filesystem can no
    longer be restored, because a restore must mount the same
    filesystem.

    Args:
        shared_filesystem_id (str):  Example: sfs-cph1rs3idesc73a2b2mg.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | Error]
    """

    kwargs = _get_kwargs(
        shared_filesystem_id=shared_filesystem_id,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    shared_filesystem_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Any | Error | None:
    """Delete shared filesystem

     Delete a shared filesystem and all of its data. The filesystem no
    longer appears in lists, and its name can be used again right away;
    a sandbox that mounts the name afterwards gets a new, empty
    filesystem. The data is removed in the background a few minutes
    later and cannot be recovered.

    Runtime snapshots of sandboxes that mounted the filesystem can no
    longer be restored, because a restore must mount the same
    filesystem.

    Args:
        shared_filesystem_id (str):  Example: sfs-cph1rs3idesc73a2b2mg.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | Error
    """

    return sync_detailed(
        shared_filesystem_id=shared_filesystem_id,
        client=client,
    ).parsed


async def asyncio_detailed(
    shared_filesystem_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[Any | Error]:
    """Delete shared filesystem

     Delete a shared filesystem and all of its data. The filesystem no
    longer appears in lists, and its name can be used again right away;
    a sandbox that mounts the name afterwards gets a new, empty
    filesystem. The data is removed in the background a few minutes
    later and cannot be recovered.

    Runtime snapshots of sandboxes that mounted the filesystem can no
    longer be restored, because a restore must mount the same
    filesystem.

    Args:
        shared_filesystem_id (str):  Example: sfs-cph1rs3idesc73a2b2mg.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | Error]
    """

    kwargs = _get_kwargs(
        shared_filesystem_id=shared_filesystem_id,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    shared_filesystem_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Any | Error | None:
    """Delete shared filesystem

     Delete a shared filesystem and all of its data. The filesystem no
    longer appears in lists, and its name can be used again right away;
    a sandbox that mounts the name afterwards gets a new, empty
    filesystem. The data is removed in the background a few minutes
    later and cannot be recovered.

    Runtime snapshots of sandboxes that mounted the filesystem can no
    longer be restored, because a restore must mount the same
    filesystem.

    Args:
        shared_filesystem_id (str):  Example: sfs-cph1rs3idesc73a2b2mg.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | Error
    """

    return (
        await asyncio_detailed(
            shared_filesystem_id=shared_filesystem_id,
            client=client,
        )
    ).parsed
