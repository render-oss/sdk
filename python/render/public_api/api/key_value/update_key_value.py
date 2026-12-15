from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.key_value_detail import KeyValueDetail
from ...models.key_value_patch_input import KeyValuePATCHInput
from ...types import Response


def _get_kwargs(
    redis_id: str,
    *,
    body: KeyValuePATCHInput,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "patch",
        "url": "/key-value/{redis_id}".format(
            redis_id=quote(str(redis_id), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Error | KeyValueDetail | None:
    if response.status_code == 200:
        response_200 = KeyValueDetail.from_dict(response.json())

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
) -> Response[Error | KeyValueDetail]:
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
    redis_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: KeyValuePATCHInput,
) -> Response[Error | KeyValueDetail]:
    """Update Key Value instance

     Update a Key Value instance by ID. Note that changing your plan, max memory policy, or persistence
    mode will restart your Key Value instance.

    Args:
        redis_id (str):
        body (KeyValuePATCHInput): Input type for updating a Key Value instance

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | KeyValueDetail]
    """

    kwargs = _get_kwargs(
        redis_id=redis_id,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    redis_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: KeyValuePATCHInput,
) -> Error | KeyValueDetail | None:
    """Update Key Value instance

     Update a Key Value instance by ID. Note that changing your plan, max memory policy, or persistence
    mode will restart your Key Value instance.

    Args:
        redis_id (str):
        body (KeyValuePATCHInput): Input type for updating a Key Value instance

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | KeyValueDetail
    """

    return sync_detailed(
        redis_id=redis_id,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    redis_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: KeyValuePATCHInput,
) -> Response[Error | KeyValueDetail]:
    """Update Key Value instance

     Update a Key Value instance by ID. Note that changing your plan, max memory policy, or persistence
    mode will restart your Key Value instance.

    Args:
        redis_id (str):
        body (KeyValuePATCHInput): Input type for updating a Key Value instance

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | KeyValueDetail]
    """

    kwargs = _get_kwargs(
        redis_id=redis_id,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    redis_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: KeyValuePATCHInput,
) -> Error | KeyValueDetail | None:
    """Update Key Value instance

     Update a Key Value instance by ID. Note that changing your plan, max memory policy, or persistence
    mode will restart your Key Value instance.

    Args:
        redis_id (str):
        body (KeyValuePATCHInput): Input type for updating a Key Value instance

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | KeyValueDetail
    """

    return (
        await asyncio_detailed(
            redis_id=redis_id,
            client=client,
            body=body,
        )
    ).parsed
