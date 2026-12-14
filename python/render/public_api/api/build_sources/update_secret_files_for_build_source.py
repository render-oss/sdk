from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.secret_file_input import SecretFileInput
from ...models.secret_file_with_cursor import SecretFileWithCursor
from ...types import Response


def _get_kwargs(
    build_source_id: str,
    *,
    body: list[SecretFileInput],
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/build-sources/{build_source_id}/secret-files".format(
            build_source_id=quote(str(build_source_id), safe=""),
        ),
    }

    _kwargs["json"] = []
    for body_item_data in body:
        body_item = body_item_data.to_dict()
        _kwargs["json"].append(body_item)

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Error | list[SecretFileWithCursor] | None:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in _response_200:
            response_200_item = SecretFileWithCursor.from_dict(response_200_item_data)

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

    if response.status_code == 406:
        response_406 = Error.from_dict(response.json())

        return response_406

    if response.status_code == 410:
        response_410 = Error.from_dict(response.json())

        return response_410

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
) -> Response[Error | list[SecretFileWithCursor]]:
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
    build_source_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: list[SecretFileInput],
) -> Response[Error | list[SecretFileWithCursor]]:
    """Update secret files

     Replace all secret files for a build source with the provided list of secret files.

    **Any of the build source's existing secret files not included in this request will be deleted.**

    This only applies to secret files set directly on the build source, not to secret files in a linked
    environment group.

    Args:
        build_source_id (str):
        body (list[SecretFileInput]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | list[SecretFileWithCursor]]
    """

    kwargs = _get_kwargs(
        build_source_id=build_source_id,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    build_source_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: list[SecretFileInput],
) -> Error | list[SecretFileWithCursor] | None:
    """Update secret files

     Replace all secret files for a build source with the provided list of secret files.

    **Any of the build source's existing secret files not included in this request will be deleted.**

    This only applies to secret files set directly on the build source, not to secret files in a linked
    environment group.

    Args:
        build_source_id (str):
        body (list[SecretFileInput]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | list[SecretFileWithCursor]
    """

    return sync_detailed(
        build_source_id=build_source_id,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    build_source_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: list[SecretFileInput],
) -> Response[Error | list[SecretFileWithCursor]]:
    """Update secret files

     Replace all secret files for a build source with the provided list of secret files.

    **Any of the build source's existing secret files not included in this request will be deleted.**

    This only applies to secret files set directly on the build source, not to secret files in a linked
    environment group.

    Args:
        build_source_id (str):
        body (list[SecretFileInput]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | list[SecretFileWithCursor]]
    """

    kwargs = _get_kwargs(
        build_source_id=build_source_id,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    build_source_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: list[SecretFileInput],
) -> Error | list[SecretFileWithCursor] | None:
    """Update secret files

     Replace all secret files for a build source with the provided list of secret files.

    **Any of the build source's existing secret files not included in this request will be deleted.**

    This only applies to secret files set directly on the build source, not to secret files in a linked
    environment group.

    Args:
        build_source_id (str):
        body (list[SecretFileInput]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | list[SecretFileWithCursor]
    """

    return (
        await asyncio_detailed(
            build_source_id=build_source_id,
            client=client,
            body=body,
        )
    ).parsed
