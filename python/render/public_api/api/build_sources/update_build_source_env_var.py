from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.env_var import EnvVar
from ...models.env_var_generate_value import EnvVarGenerateValue
from ...models.env_var_value import EnvVarValue
from ...models.error import Error
from ...types import Response


def _get_kwargs(
    build_source_id: str,
    env_var_key: str,
    *,
    body: EnvVarGenerateValue | EnvVarValue,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/build-sources/{build_source_id}/env-vars/{env_var_key}".format(
            build_source_id=quote(str(build_source_id), safe=""),
            env_var_key=quote(str(env_var_key), safe=""),
        ),
    }

    if isinstance(body, EnvVarValue):
        _kwargs["json"] = body.to_dict()
    else:
        _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> EnvVar | Error | None:
    if response.status_code == 200:
        response_200 = EnvVar.from_dict(response.json())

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


def _build_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Response[EnvVar | Error]:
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
    env_var_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: EnvVarGenerateValue | EnvVarValue,
) -> Response[EnvVar | Error]:
    """Add or update environment variable

     Add or update a particular environment variable for a particular build source.

    This only applies to environment variables set directly on the build source, not to environment
    variables in a linked environment group.

    Args:
        build_source_id (str):
        env_var_key (str):
        body (EnvVarGenerateValue | EnvVarValue):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[EnvVar | Error]
    """

    kwargs = _get_kwargs(
        build_source_id=build_source_id,
        env_var_key=env_var_key,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    build_source_id: str,
    env_var_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: EnvVarGenerateValue | EnvVarValue,
) -> EnvVar | Error | None:
    """Add or update environment variable

     Add or update a particular environment variable for a particular build source.

    This only applies to environment variables set directly on the build source, not to environment
    variables in a linked environment group.

    Args:
        build_source_id (str):
        env_var_key (str):
        body (EnvVarGenerateValue | EnvVarValue):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        EnvVar | Error
    """

    return sync_detailed(
        build_source_id=build_source_id,
        env_var_key=env_var_key,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    build_source_id: str,
    env_var_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: EnvVarGenerateValue | EnvVarValue,
) -> Response[EnvVar | Error]:
    """Add or update environment variable

     Add or update a particular environment variable for a particular build source.

    This only applies to environment variables set directly on the build source, not to environment
    variables in a linked environment group.

    Args:
        build_source_id (str):
        env_var_key (str):
        body (EnvVarGenerateValue | EnvVarValue):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[EnvVar | Error]
    """

    kwargs = _get_kwargs(
        build_source_id=build_source_id,
        env_var_key=env_var_key,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    build_source_id: str,
    env_var_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: EnvVarGenerateValue | EnvVarValue,
) -> EnvVar | Error | None:
    """Add or update environment variable

     Add or update a particular environment variable for a particular build source.

    This only applies to environment variables set directly on the build source, not to environment
    variables in a linked environment group.

    Args:
        build_source_id (str):
        env_var_key (str):
        body (EnvVarGenerateValue | EnvVarValue):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        EnvVar | Error
    """

    return (
        await asyncio_detailed(
            build_source_id=build_source_id,
            env_var_key=env_var_key,
            client=client,
            body=body,
        )
    ).parsed
