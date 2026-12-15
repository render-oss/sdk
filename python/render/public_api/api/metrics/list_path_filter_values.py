from http import HTTPStatus
from typing import Any, cast

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    resource: str | Unset = UNSET,
    service: str | Unset = UNSET,
    project: str | Unset = UNSET,
    environment: str | Unset = UNSET,
    host: str | Unset = UNSET,
    status_code: str | Unset = UNSET,
    path: str | Unset = UNSET,
    region: str | Unset = UNSET,
) -> dict[str, Any]:
    params: dict[str, Any] = {}

    params["resource"] = resource

    params["service"] = service

    params["project"] = project

    params["environment"] = environment

    params["host"] = host

    params["statusCode"] = status_code

    params["path"] = path

    params["region"] = region

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/metrics/filters/path",
        "params": params,
    }

    return _kwargs


def _parse_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Error | list[str] | None:
    if response.status_code == 200:
        response_200 = cast(list[str], response.json())

        return response_200

    if response.status_code == 400:
        response_400 = Error.from_dict(response.json())

        return response_400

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


def _build_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Response[Error | list[str]]:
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
    resource: str | Unset = UNSET,
    service: str | Unset = UNSET,
    project: str | Unset = UNSET,
    environment: str | Unset = UNSET,
    host: str | Unset = UNSET,
    status_code: str | Unset = UNSET,
    path: str | Unset = UNSET,
    region: str | Unset = UNSET,
) -> Response[Error | list[str]]:
    """List queryable paths

     The path suggestions are based on the most recent 5000 log lines as filtered by the provided filters

    Args:
        resource (str | Unset):  Example: srv-xxxxx.
        service (str | Unset):  Example: srv-xxxxx.
        project (str | Unset):  Example: prj-xxxxx.
        environment (str | Unset):  Example: evm-xxxxx.
        host (str | Unset):  Example: example.com.
        status_code (str | Unset):  Example: 200.
        path (str | Unset):  Example: /graphql.
        region (str | Unset):  Example: oregon.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | list[str]]
    """

    kwargs = _get_kwargs(
        resource=resource,
        service=service,
        project=project,
        environment=environment,
        host=host,
        status_code=status_code,
        path=path,
        region=region,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient | Client,
    resource: str | Unset = UNSET,
    service: str | Unset = UNSET,
    project: str | Unset = UNSET,
    environment: str | Unset = UNSET,
    host: str | Unset = UNSET,
    status_code: str | Unset = UNSET,
    path: str | Unset = UNSET,
    region: str | Unset = UNSET,
) -> Error | list[str] | None:
    """List queryable paths

     The path suggestions are based on the most recent 5000 log lines as filtered by the provided filters

    Args:
        resource (str | Unset):  Example: srv-xxxxx.
        service (str | Unset):  Example: srv-xxxxx.
        project (str | Unset):  Example: prj-xxxxx.
        environment (str | Unset):  Example: evm-xxxxx.
        host (str | Unset):  Example: example.com.
        status_code (str | Unset):  Example: 200.
        path (str | Unset):  Example: /graphql.
        region (str | Unset):  Example: oregon.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | list[str]
    """

    return sync_detailed(
        client=client,
        resource=resource,
        service=service,
        project=project,
        environment=environment,
        host=host,
        status_code=status_code,
        path=path,
        region=region,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient | Client,
    resource: str | Unset = UNSET,
    service: str | Unset = UNSET,
    project: str | Unset = UNSET,
    environment: str | Unset = UNSET,
    host: str | Unset = UNSET,
    status_code: str | Unset = UNSET,
    path: str | Unset = UNSET,
    region: str | Unset = UNSET,
) -> Response[Error | list[str]]:
    """List queryable paths

     The path suggestions are based on the most recent 5000 log lines as filtered by the provided filters

    Args:
        resource (str | Unset):  Example: srv-xxxxx.
        service (str | Unset):  Example: srv-xxxxx.
        project (str | Unset):  Example: prj-xxxxx.
        environment (str | Unset):  Example: evm-xxxxx.
        host (str | Unset):  Example: example.com.
        status_code (str | Unset):  Example: 200.
        path (str | Unset):  Example: /graphql.
        region (str | Unset):  Example: oregon.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | list[str]]
    """

    kwargs = _get_kwargs(
        resource=resource,
        service=service,
        project=project,
        environment=environment,
        host=host,
        status_code=status_code,
        path=path,
        region=region,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient | Client,
    resource: str | Unset = UNSET,
    service: str | Unset = UNSET,
    project: str | Unset = UNSET,
    environment: str | Unset = UNSET,
    host: str | Unset = UNSET,
    status_code: str | Unset = UNSET,
    path: str | Unset = UNSET,
    region: str | Unset = UNSET,
) -> Error | list[str] | None:
    """List queryable paths

     The path suggestions are based on the most recent 5000 log lines as filtered by the provided filters

    Args:
        resource (str | Unset):  Example: srv-xxxxx.
        service (str | Unset):  Example: srv-xxxxx.
        project (str | Unset):  Example: prj-xxxxx.
        environment (str | Unset):  Example: evm-xxxxx.
        host (str | Unset):  Example: example.com.
        status_code (str | Unset):  Example: 200.
        path (str | Unset):  Example: /graphql.
        region (str | Unset):  Example: oregon.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | list[str]
    """

    return (
        await asyncio_detailed(
            client=client,
            resource=resource,
            service=service,
            project=project,
            environment=environment,
            host=host,
            status_code=status_code,
            path=path,
            region=region,
        )
    ).parsed
