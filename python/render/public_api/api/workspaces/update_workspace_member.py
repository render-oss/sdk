from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.team_member import TeamMember
from ...models.update_workspace_member_body import UpdateWorkspaceMemberBody
from ...types import Response


def _get_kwargs(
    owner_id: str,
    user_id: str,
    *,
    body: UpdateWorkspaceMemberBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "patch",
        "url": "/owners/{owner_id}/members/{user_id}".format(
            owner_id=quote(str(owner_id), safe=""),
            user_id=quote(str(user_id), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Error | TeamMember | None:
    if response.status_code == 200:
        response_200 = TeamMember.from_dict(response.json())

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


def _build_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Response[Error | TeamMember]:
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
    owner_id: str,
    user_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: UpdateWorkspaceMemberBody,
) -> Response[Error | TeamMember]:
    """Update workspace member role

     Update the role of an existing workspace member.

    Args:
        owner_id (str):
        user_id (str):  Example: usr-5k6m7n8p9q0r1s2t3u4v.
        body (UpdateWorkspaceMemberBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | TeamMember]
    """

    kwargs = _get_kwargs(
        owner_id=owner_id,
        user_id=user_id,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    owner_id: str,
    user_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: UpdateWorkspaceMemberBody,
) -> Error | TeamMember | None:
    """Update workspace member role

     Update the role of an existing workspace member.

    Args:
        owner_id (str):
        user_id (str):  Example: usr-5k6m7n8p9q0r1s2t3u4v.
        body (UpdateWorkspaceMemberBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | TeamMember
    """

    return sync_detailed(
        owner_id=owner_id,
        user_id=user_id,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    owner_id: str,
    user_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: UpdateWorkspaceMemberBody,
) -> Response[Error | TeamMember]:
    """Update workspace member role

     Update the role of an existing workspace member.

    Args:
        owner_id (str):
        user_id (str):  Example: usr-5k6m7n8p9q0r1s2t3u4v.
        body (UpdateWorkspaceMemberBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | TeamMember]
    """

    kwargs = _get_kwargs(
        owner_id=owner_id,
        user_id=user_id,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    owner_id: str,
    user_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: UpdateWorkspaceMemberBody,
) -> Error | TeamMember | None:
    """Update workspace member role

     Update the role of an existing workspace member.

    Args:
        owner_id (str):
        user_id (str):  Example: usr-5k6m7n8p9q0r1s2t3u4v.
        body (UpdateWorkspaceMemberBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | TeamMember
    """

    return (
        await asyncio_detailed(
            owner_id=owner_id,
            user_id=user_id,
            client=client,
            body=body,
        )
    ).parsed
