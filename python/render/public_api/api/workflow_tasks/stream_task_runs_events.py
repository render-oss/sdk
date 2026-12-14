from http import HTTPStatus
from typing import Any

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.stream_task_runs_events_accept import StreamTaskRunsEventsAccept
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    task_run_ids: list[str],
    accept: StreamTaskRunsEventsAccept | Unset = UNSET,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}
    if not isinstance(accept, Unset):
        headers["Accept"] = str(accept)

    params: dict[str, Any] = {}

    json_task_run_ids = task_run_ids

    params["taskRunIds"] = json_task_run_ids

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/task-runs/events",
        "params": params,
    }

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Error | str | None:
    if response.status_code == 200:
        response_200 = response.text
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


def _build_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Response[Error | str]:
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
    task_run_ids: list[str],
    accept: StreamTaskRunsEventsAccept | Unset = UNSET,
) -> Response[Error | str]:
    """Stream realtime events (SSE)

     Establishes a unidirectional event stream. The server sends events as lines
    formatted per the SSE spec. Clients should set `Accept: text/event-stream`
    and keep the connection open.

    The server sends a `task.completed` event whenever a requested task run reaches
    any terminal state (`completed`, `failed`, or `canceled`).
    The `status` field of the payload indicates which state was reached.

    The server automatically closes the stream in the following cases:

    - All requested task runs have reached a terminal state.
    - The stream has not sent any events for 30 minutes.

    For tasks with a timeout higher than 30 minutes, waiting clients should fall back
    to polling with the [Retrieve task run](https://api-docs.render.com/reference/gettaskrun)
    endpoint.

    Args:
        task_run_ids (list[str]):  Example: ['trn-1234', 'trn-5678'].
        accept (StreamTaskRunsEventsAccept | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | str]
    """

    kwargs = _get_kwargs(
        task_run_ids=task_run_ids,
        accept=accept,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient | Client,
    task_run_ids: list[str],
    accept: StreamTaskRunsEventsAccept | Unset = UNSET,
) -> Error | str | None:
    """Stream realtime events (SSE)

     Establishes a unidirectional event stream. The server sends events as lines
    formatted per the SSE spec. Clients should set `Accept: text/event-stream`
    and keep the connection open.

    The server sends a `task.completed` event whenever a requested task run reaches
    any terminal state (`completed`, `failed`, or `canceled`).
    The `status` field of the payload indicates which state was reached.

    The server automatically closes the stream in the following cases:

    - All requested task runs have reached a terminal state.
    - The stream has not sent any events for 30 minutes.

    For tasks with a timeout higher than 30 minutes, waiting clients should fall back
    to polling with the [Retrieve task run](https://api-docs.render.com/reference/gettaskrun)
    endpoint.

    Args:
        task_run_ids (list[str]):  Example: ['trn-1234', 'trn-5678'].
        accept (StreamTaskRunsEventsAccept | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | str
    """

    return sync_detailed(
        client=client,
        task_run_ids=task_run_ids,
        accept=accept,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient | Client,
    task_run_ids: list[str],
    accept: StreamTaskRunsEventsAccept | Unset = UNSET,
) -> Response[Error | str]:
    """Stream realtime events (SSE)

     Establishes a unidirectional event stream. The server sends events as lines
    formatted per the SSE spec. Clients should set `Accept: text/event-stream`
    and keep the connection open.

    The server sends a `task.completed` event whenever a requested task run reaches
    any terminal state (`completed`, `failed`, or `canceled`).
    The `status` field of the payload indicates which state was reached.

    The server automatically closes the stream in the following cases:

    - All requested task runs have reached a terminal state.
    - The stream has not sent any events for 30 minutes.

    For tasks with a timeout higher than 30 minutes, waiting clients should fall back
    to polling with the [Retrieve task run](https://api-docs.render.com/reference/gettaskrun)
    endpoint.

    Args:
        task_run_ids (list[str]):  Example: ['trn-1234', 'trn-5678'].
        accept (StreamTaskRunsEventsAccept | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | str]
    """

    kwargs = _get_kwargs(
        task_run_ids=task_run_ids,
        accept=accept,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient | Client,
    task_run_ids: list[str],
    accept: StreamTaskRunsEventsAccept | Unset = UNSET,
) -> Error | str | None:
    """Stream realtime events (SSE)

     Establishes a unidirectional event stream. The server sends events as lines
    formatted per the SSE spec. Clients should set `Accept: text/event-stream`
    and keep the connection open.

    The server sends a `task.completed` event whenever a requested task run reaches
    any terminal state (`completed`, `failed`, or `canceled`).
    The `status` field of the payload indicates which state was reached.

    The server automatically closes the stream in the following cases:

    - All requested task runs have reached a terminal state.
    - The stream has not sent any events for 30 minutes.

    For tasks with a timeout higher than 30 minutes, waiting clients should fall back
    to polling with the [Retrieve task run](https://api-docs.render.com/reference/gettaskrun)
    endpoint.

    Args:
        task_run_ids (list[str]):  Example: ['trn-1234', 'trn-5678'].
        accept (StreamTaskRunsEventsAccept | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | str
    """

    return (
        await asyncio_detailed(
            client=client,
            task_run_ids=task_run_ids,
            accept=accept,
        )
    ).parsed
