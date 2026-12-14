from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.deliver_flow_run_signal import DeliverFlowRunSignal
from ...models.error import Error
from ...models.flow_run_signal import FlowRunSignal
from ...types import UNSET, Response, Unset


def _get_kwargs(
    flow_run_id: str,
    channel_name: str,
    *,
    body: DeliverFlowRunSignal | Unset = UNSET,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/flow-runs/{flow_run_id}/signals/{channel_name}".format(
            flow_run_id=quote(str(flow_run_id), safe=""),
            channel_name=quote(str(channel_name), safe=""),
        ),
    }

    if not isinstance(body, Unset):
        _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(*, client: AuthenticatedClient | Client, response: httpx2.Response) -> Error | FlowRunSignal | None:
    if response.status_code == 201:
        response_201 = FlowRunSignal.from_dict(response.json())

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
) -> Response[Error | FlowRunSignal]:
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
    flow_run_id: str,
    channel_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: DeliverFlowRunSignal | Unset = UNSET,
) -> Response[Error | FlowRunSignal]:
    """Deliver flow run signal

     Deliver a signal to an active flow run on the provided channel. The flow receives the signal's
    payload when it waits on that channel. Returns 404 if the flow run doesn't exist, and 409 if it has
    already finished.

    Args:
        flow_run_id (str):
        channel_name (str):
        body (DeliverFlowRunSignal | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | FlowRunSignal]
    """

    kwargs = _get_kwargs(
        flow_run_id=flow_run_id,
        channel_name=channel_name,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    flow_run_id: str,
    channel_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: DeliverFlowRunSignal | Unset = UNSET,
) -> Error | FlowRunSignal | None:
    """Deliver flow run signal

     Deliver a signal to an active flow run on the provided channel. The flow receives the signal's
    payload when it waits on that channel. Returns 404 if the flow run doesn't exist, and 409 if it has
    already finished.

    Args:
        flow_run_id (str):
        channel_name (str):
        body (DeliverFlowRunSignal | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | FlowRunSignal
    """

    return sync_detailed(
        flow_run_id=flow_run_id,
        channel_name=channel_name,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    flow_run_id: str,
    channel_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: DeliverFlowRunSignal | Unset = UNSET,
) -> Response[Error | FlowRunSignal]:
    """Deliver flow run signal

     Deliver a signal to an active flow run on the provided channel. The flow receives the signal's
    payload when it waits on that channel. Returns 404 if the flow run doesn't exist, and 409 if it has
    already finished.

    Args:
        flow_run_id (str):
        channel_name (str):
        body (DeliverFlowRunSignal | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Error | FlowRunSignal]
    """

    kwargs = _get_kwargs(
        flow_run_id=flow_run_id,
        channel_name=channel_name,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    flow_run_id: str,
    channel_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: DeliverFlowRunSignal | Unset = UNSET,
) -> Error | FlowRunSignal | None:
    """Deliver flow run signal

     Deliver a signal to an active flow run on the provided channel. The flow receives the signal's
    payload when it waits on that channel. Returns 404 if the flow run doesn't exist, and 409 if it has
    already finished.

    Args:
        flow_run_id (str):
        channel_name (str):
        body (DeliverFlowRunSignal | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Error | FlowRunSignal
    """

    return (
        await asyncio_detailed(
            flow_run_id=flow_run_id,
            channel_name=channel_name,
            client=client,
            body=body,
        )
    ).parsed
