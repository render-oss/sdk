from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.build_with_deploys import BuildWithDeploys
from ...models.error import Error
from ...models.trigger_build_source_build_body import TriggerBuildSourceBuildBody
from ...types import UNSET, Response, Unset


def _get_kwargs(
    build_source_id: str,
    *,
    body: TriggerBuildSourceBuildBody | Unset = UNSET,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/build-sources/{build_source_id}/builds".format(
            build_source_id=quote(str(build_source_id), safe=""),
        ),
    }

    if not isinstance(body, Unset):
        _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> BuildWithDeploys | Error | None:
    if response.status_code == 201:
        response_201 = BuildWithDeploys.from_dict(response.json())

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
) -> Response[BuildWithDeploys | Error]:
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
    body: TriggerBuildSourceBuildBody | Unset = UNSET,
) -> Response[BuildWithDeploys | Error]:
    """Trigger a build

     Start a new build of the build source, even if an up-to-date build
    already exists. Builds at the current HEAD of the build source's branch
    unless `commitId` is specified.

    By default, all services linked to the build source with autodeploy enabled
    will be deployed. Use `deploy.serviceScope` to override this and choose specific
    linked services.

    Updating a build source or its build-time environment (env vars,
    secret files, env groups) with the REST API does not build it. Call
    this endpoint after those changes to build them.

    Only `git` build sources can be built.

    Args:
        build_source_id (str):
        body (TriggerBuildSourceBuildBody | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[BuildWithDeploys | Error]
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
    body: TriggerBuildSourceBuildBody | Unset = UNSET,
) -> BuildWithDeploys | Error | None:
    """Trigger a build

     Start a new build of the build source, even if an up-to-date build
    already exists. Builds at the current HEAD of the build source's branch
    unless `commitId` is specified.

    By default, all services linked to the build source with autodeploy enabled
    will be deployed. Use `deploy.serviceScope` to override this and choose specific
    linked services.

    Updating a build source or its build-time environment (env vars,
    secret files, env groups) with the REST API does not build it. Call
    this endpoint after those changes to build them.

    Only `git` build sources can be built.

    Args:
        build_source_id (str):
        body (TriggerBuildSourceBuildBody | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        BuildWithDeploys | Error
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
    body: TriggerBuildSourceBuildBody | Unset = UNSET,
) -> Response[BuildWithDeploys | Error]:
    """Trigger a build

     Start a new build of the build source, even if an up-to-date build
    already exists. Builds at the current HEAD of the build source's branch
    unless `commitId` is specified.

    By default, all services linked to the build source with autodeploy enabled
    will be deployed. Use `deploy.serviceScope` to override this and choose specific
    linked services.

    Updating a build source or its build-time environment (env vars,
    secret files, env groups) with the REST API does not build it. Call
    this endpoint after those changes to build them.

    Only `git` build sources can be built.

    Args:
        build_source_id (str):
        body (TriggerBuildSourceBuildBody | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[BuildWithDeploys | Error]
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
    body: TriggerBuildSourceBuildBody | Unset = UNSET,
) -> BuildWithDeploys | Error | None:
    """Trigger a build

     Start a new build of the build source, even if an up-to-date build
    already exists. Builds at the current HEAD of the build source's branch
    unless `commitId` is specified.

    By default, all services linked to the build source with autodeploy enabled
    will be deployed. Use `deploy.serviceScope` to override this and choose specific
    linked services.

    Updating a build source or its build-time environment (env vars,
    secret files, env groups) with the REST API does not build it. Call
    this endpoint after those changes to build them.

    Only `git` build sources can be built.

    Args:
        build_source_id (str):
        body (TriggerBuildSourceBuildBody | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        BuildWithDeploys | Error
    """

    return (
        await asyncio_detailed(
            build_source_id=build_source_id,
            client=client,
            body=body,
        )
    ).parsed
