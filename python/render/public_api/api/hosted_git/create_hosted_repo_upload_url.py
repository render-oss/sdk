from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.upload_url import UploadUrl
from ...types import UNSET, Response, Unset


def _get_kwargs(
    hosted_repo_id: str,
    *,
    branch: str | Unset = UNSET,
) -> dict[str, Any]:
    params: dict[str, Any] = {}

    params["branch"] = branch

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/hosted-repos/{hosted_repo_id}/source".format(
            hosted_repo_id=quote(str(hosted_repo_id), safe=""),
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Error | UploadUrl | None:
    if response.status_code == 200:
        response_200 = UploadUrl.from_dict(response.json())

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


def _build_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Response[Error | UploadUrl]:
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
    branch: str | Unset = UNSET,
) -> Response[Error | UploadUrl]:
    """Create an upload URL

     Return the signed URL that takes one upload of a gzipped tarball, for a client that can't follow a
    redirect with its upload. `PUT` the tarball to the URL.

    Args:
        hosted_repo_id (str):  Example: hrp-d04m9b1r0fns73ckp94f.
        branch (str | Unset):  Example: main.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | UploadUrl]
    """

    kwargs = _get_kwargs(
        hosted_repo_id=hosted_repo_id,
        branch=branch,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    hosted_repo_id: str,
    *,
    client: AuthenticatedClient | Client,
    branch: str | Unset = UNSET,
) -> Error | UploadUrl | None:
    """Create an upload URL

     Return the signed URL that takes one upload of a gzipped tarball, for a client that can't follow a
    redirect with its upload. `PUT` the tarball to the URL.

    Args:
        hosted_repo_id (str):  Example: hrp-d04m9b1r0fns73ckp94f.
        branch (str | Unset):  Example: main.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | UploadUrl
    """

    return sync_detailed(
        hosted_repo_id=hosted_repo_id,
        client=client,
        branch=branch,
    ).parsed


async def asyncio_detailed(
    hosted_repo_id: str,
    *,
    client: AuthenticatedClient | Client,
    branch: str | Unset = UNSET,
) -> Response[Error | UploadUrl]:
    """Create an upload URL

     Return the signed URL that takes one upload of a gzipped tarball, for a client that can't follow a
    redirect with its upload. `PUT` the tarball to the URL.

    Args:
        hosted_repo_id (str):  Example: hrp-d04m9b1r0fns73ckp94f.
        branch (str | Unset):  Example: main.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | UploadUrl]
    """

    kwargs = _get_kwargs(
        hosted_repo_id=hosted_repo_id,
        branch=branch,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    hosted_repo_id: str,
    *,
    client: AuthenticatedClient | Client,
    branch: str | Unset = UNSET,
) -> Error | UploadUrl | None:
    """Create an upload URL

     Return the signed URL that takes one upload of a gzipped tarball, for a client that can't follow a
    redirect with its upload. `PUT` the tarball to the URL.

    Args:
        hosted_repo_id (str):  Example: hrp-d04m9b1r0fns73ckp94f.
        branch (str | Unset):  Example: main.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | UploadUrl
    """

    return (
        await asyncio_detailed(
            hosted_repo_id=hosted_repo_id,
            client=client,
            branch=branch,
        )
    ).parsed
