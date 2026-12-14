from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...types import Response


def _get_kwargs(
    hosted_repo_id: str,
) -> dict[str, Any]:
    _kwargs: dict[str, Any] = {
        "method": "delete",
        "url": "/hosted-repos/{hosted_repo_id}".format(
            hosted_repo_id=quote(str(hosted_repo_id), safe=""),
        ),
    }

    return _kwargs


def _parse_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Any | Error | None:
    if response.status_code == 204:
        response_204 = cast(Any, None)
        return response_204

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
    hosted_repo_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[Any | Error]:
    """Delete hosted repo

     Delete a hosted repo that nothing uses, with all its branches and commits. Its name stays taken for
    10 minutes.

    A 5xx error after the delete starts leaves the repo hidden, with no new git credentials. A retry
    finishes the delete.

    Args:
        hosted_repo_id (str):  Example: hrp-d04m9b1r0fns73ckp94f.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | Error]
    """

    kwargs = _get_kwargs(
        hosted_repo_id=hosted_repo_id,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    hosted_repo_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Any | Error | None:
    """Delete hosted repo

     Delete a hosted repo that nothing uses, with all its branches and commits. Its name stays taken for
    10 minutes.

    A 5xx error after the delete starts leaves the repo hidden, with no new git credentials. A retry
    finishes the delete.

    Args:
        hosted_repo_id (str):  Example: hrp-d04m9b1r0fns73ckp94f.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | Error
    """

    return sync_detailed(
        hosted_repo_id=hosted_repo_id,
        client=client,
    ).parsed


async def asyncio_detailed(
    hosted_repo_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[Any | Error]:
    """Delete hosted repo

     Delete a hosted repo that nothing uses, with all its branches and commits. Its name stays taken for
    10 minutes.

    A 5xx error after the delete starts leaves the repo hidden, with no new git credentials. A retry
    finishes the delete.

    Args:
        hosted_repo_id (str):  Example: hrp-d04m9b1r0fns73ckp94f.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | Error]
    """

    kwargs = _get_kwargs(
        hosted_repo_id=hosted_repo_id,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    hosted_repo_id: str,
    *,
    client: AuthenticatedClient | Client,
) -> Any | Error | None:
    """Delete hosted repo

     Delete a hosted repo that nothing uses, with all its branches and commits. Its name stays taken for
    10 minutes.

    A 5xx error after the delete starts leaves the repo hidden, with no new git credentials. A retry
    finishes the delete.

    Args:
        hosted_repo_id (str):  Example: hrp-d04m9b1r0fns73ckp94f.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | Error
    """

    return (
        await asyncio_detailed(
            hosted_repo_id=hosted_repo_id,
            client=client,
        )
    ).parsed
