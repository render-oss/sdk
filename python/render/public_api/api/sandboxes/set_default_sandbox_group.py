from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.sandbox_group import SandboxGroup
from ...types import Response


def _get_kwargs(
    sandbox_group_id: str,
) -> dict[str, Any]:
    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/sandbox-groups/{sandbox_group_id}/set-default".format(
            sandbox_group_id=quote(str(sandbox_group_id), safe=""),
        ),
    }

    return _kwargs


def _parse_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Error | SandboxGroup | None:
    if response.status_code == 200:
        response_200 = SandboxGroup.from_dict(response.json())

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
) -> Response[Error | SandboxGroup]:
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
    sandbox_group_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[Error | SandboxGroup]:
    """Set default sandbox group

     Set a sandbox group as its workspace's default. Sandbox create requests that omit `sandboxGroupId`
    use this group. The previous default remains available as a regular group. Setting the current
    default returns it unchanged.

    Args:
        sandbox_group_id (str): The ID of the sandbox group. Example: sbg-cph1rs3idesc73a2b2mg.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | SandboxGroup]
    """

    kwargs = _get_kwargs(
        sandbox_group_id=sandbox_group_id,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    sandbox_group_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Error | SandboxGroup | None:
    """Set default sandbox group

     Set a sandbox group as its workspace's default. Sandbox create requests that omit `sandboxGroupId`
    use this group. The previous default remains available as a regular group. Setting the current
    default returns it unchanged.

    Args:
        sandbox_group_id (str): The ID of the sandbox group. Example: sbg-cph1rs3idesc73a2b2mg.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | SandboxGroup
    """

    return sync_detailed(
        sandbox_group_id=sandbox_group_id,
        client=client,
    ).parsed


async def asyncio_detailed(
    sandbox_group_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[Error | SandboxGroup]:
    """Set default sandbox group

     Set a sandbox group as its workspace's default. Sandbox create requests that omit `sandboxGroupId`
    use this group. The previous default remains available as a regular group. Setting the current
    default returns it unchanged.

    Args:
        sandbox_group_id (str): The ID of the sandbox group. Example: sbg-cph1rs3idesc73a2b2mg.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | SandboxGroup]
    """

    kwargs = _get_kwargs(
        sandbox_group_id=sandbox_group_id,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    sandbox_group_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Error | SandboxGroup | None:
    """Set default sandbox group

     Set a sandbox group as its workspace's default. Sandbox create requests that omit `sandboxGroupId`
    use this group. The previous default remains available as a regular group. Setting the current
    default returns it unchanged.

    Args:
        sandbox_group_id (str): The ID of the sandbox group. Example: sbg-cph1rs3idesc73a2b2mg.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | SandboxGroup
    """

    return (
        await asyncio_detailed(
            sandbox_group_id=sandbox_group_id,
            client=client,
        )
    ).parsed
