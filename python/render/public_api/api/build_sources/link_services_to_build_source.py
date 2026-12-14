from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.build_source_link_services_result import BuildSourceLinkServicesResult
from ...models.error import Error
from ...models.link_services_to_build_source_body import LinkServicesToBuildSourceBody
from ...types import Response


def _get_kwargs(
    build_source_id: str,
    *,
    body: LinkServicesToBuildSourceBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/build-sources/{build_source_id}/services".format(
            build_source_id=quote(str(build_source_id), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> BuildSourceLinkServicesResult | Error | None:
    if response.status_code == 200:
        response_200 = BuildSourceLinkServicesResult.from_dict(response.json())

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
) -> Response[BuildSourceLinkServicesResult | Error]:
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
    body: LinkServicesToBuildSourceBody,
) -> Response[BuildSourceLinkServicesResult | Error]:
    """Link services

     Link services to a build source. Each service links on its own: a
    service that fails to link doesn't stop the others, and its entry in
    `services` says why. Nothing links when the build source would pass
    150 linked services, or when `deploy` is invalid.

    By default, each newly linked service with autodeploy enabled deploys.
    Use `deploy.serviceScope` to deploy none of them (`none`), or to choose
    which of them deploy (`custom`), regardless of their autodeploy
    setting. With `custom`, `deploy.serviceIds` must also be in
    `serviceIds`.

    The services that deploy share one build. If the build source has an
    up-to-date build, they deploy it instead of starting a new one.

    Args:
        build_source_id (str):
        body (LinkServicesToBuildSourceBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[BuildSourceLinkServicesResult | Error]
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
    body: LinkServicesToBuildSourceBody,
) -> BuildSourceLinkServicesResult | Error | None:
    """Link services

     Link services to a build source. Each service links on its own: a
    service that fails to link doesn't stop the others, and its entry in
    `services` says why. Nothing links when the build source would pass
    150 linked services, or when `deploy` is invalid.

    By default, each newly linked service with autodeploy enabled deploys.
    Use `deploy.serviceScope` to deploy none of them (`none`), or to choose
    which of them deploy (`custom`), regardless of their autodeploy
    setting. With `custom`, `deploy.serviceIds` must also be in
    `serviceIds`.

    The services that deploy share one build. If the build source has an
    up-to-date build, they deploy it instead of starting a new one.

    Args:
        build_source_id (str):
        body (LinkServicesToBuildSourceBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        BuildSourceLinkServicesResult | Error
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
    body: LinkServicesToBuildSourceBody,
) -> Response[BuildSourceLinkServicesResult | Error]:
    """Link services

     Link services to a build source. Each service links on its own: a
    service that fails to link doesn't stop the others, and its entry in
    `services` says why. Nothing links when the build source would pass
    150 linked services, or when `deploy` is invalid.

    By default, each newly linked service with autodeploy enabled deploys.
    Use `deploy.serviceScope` to deploy none of them (`none`), or to choose
    which of them deploy (`custom`), regardless of their autodeploy
    setting. With `custom`, `deploy.serviceIds` must also be in
    `serviceIds`.

    The services that deploy share one build. If the build source has an
    up-to-date build, they deploy it instead of starting a new one.

    Args:
        build_source_id (str):
        body (LinkServicesToBuildSourceBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[BuildSourceLinkServicesResult | Error]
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
    body: LinkServicesToBuildSourceBody,
) -> BuildSourceLinkServicesResult | Error | None:
    """Link services

     Link services to a build source. Each service links on its own: a
    service that fails to link doesn't stop the others, and its entry in
    `services` says why. Nothing links when the build source would pass
    150 linked services, or when `deploy` is invalid.

    By default, each newly linked service with autodeploy enabled deploys.
    Use `deploy.serviceScope` to deploy none of them (`none`), or to choose
    which of them deploy (`custom`), regardless of their autodeploy
    setting. With `custom`, `deploy.serviceIds` must also be in
    `serviceIds`.

    The services that deploy share one build. If the build source has an
    up-to-date build, they deploy it instead of starting a new one.

    Args:
        build_source_id (str):
        body (LinkServicesToBuildSourceBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        BuildSourceLinkServicesResult | Error
    """

    return (
        await asyncio_detailed(
            build_source_id=build_source_id,
            client=client,
            body=body,
        )
    ).parsed
