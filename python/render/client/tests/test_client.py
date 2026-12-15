#!/usr/bin/env python3
"""Unit tests for the Render REST API client functionality."""

import datetime
import json
from typing import Any

import pytest

from render.client import (
    Client,
    ListFlowRunsParams,
    ListTaskRunsParams,
    WorkflowsService,
    _flow_wait,
)
from render.client.errors import ClientError, FlowRunError, ServerError
from render.client.workflows import AwaitableTaskRun
from render.public_api.models.error import Error
from render.public_api.models.flow_run import FlowRun
from render.public_api.models.flow_run_details import FlowRunDetails
from render.public_api.models.flow_run_status import FlowRunStatus
from render.public_api.models.flow_run_with_cursor import FlowRunWithCursor
from render.public_api.models.task_run import TaskRun
from render.public_api.models.task_run_details import TaskRunDetails
from render.public_api.models.task_run_status import TaskRunStatus
from render.public_api.types import UNSET, Response


# Fixtures
@pytest.fixture
def mock_task_run(mocker):
    return TaskRun(
        id="trn-test123",
        status=TaskRunStatus.RUNNING,
        completed_at=UNSET,
        parent_task_run_id=None,
        root_task_run_id=None,
        retries=0,
        attempts=[],
        started_at=UNSET,
        task_id=None,
    )


@pytest.fixture
def mock_task_run_details(mocker):
    return TaskRunDetails(
        id="trn-test123",
        status=TaskRunStatus.COMPLETED,
        error=None,
        completed_at=datetime.datetime.now(),
        results=[42],
        input_=[42],
        parent_task_run_id=None,
        root_task_run_id=None,
        retries=0,
        attempts=[],
        started_at=None,
        task_id=None,
    )


@pytest.fixture
def mock_authenticated_client(mocker):
    """Create a mock authenticated client."""
    client = mocker.Mock()
    client._base_url = "https://api.test.com/v1"
    return client


@pytest.fixture
def client(mocker, mock_authenticated_client):
    """Create a Client instance with mocked dependencies."""
    mocker.patch(
        "render.client.client.AuthenticatedClient",
        return_value=mock_authenticated_client,
    )
    return Client("test-token", base_url="https://api.test.com")


@pytest.fixture
def workflows_service(client):
    """Create a WorkflowsService instance."""
    return client.workflows


@pytest.fixture
def mock_cancel_task_run_asyncio(mocker):
    return mocker.patch(
        "render.public_api.api.workflow_tasks.cancel_task_run.asyncio_detailed"
    )


@pytest.fixture
def mock_list_task_runs_asyncio(mocker):
    return mocker.patch(
        "render.public_api.api.workflow_tasks.list_task_runs.asyncio_detailed"
    )


@pytest.fixture
def mock_create_task_asyncio(mocker):
    return mocker.patch(
        "render.public_api.api.workflow_tasks.create_task.asyncio_detailed"
    )


@pytest.fixture
def mock_get_task_run_asyncio(mocker):
    return mocker.patch(
        "render.public_api.api.workflow_tasks.get_task_run.asyncio_detailed"
    )


@pytest.mark.asyncio
async def test_start_task_success(
    mock_create_task_asyncio, workflows_service, mock_task_run
):
    """Test successful task start."""
    mock_create_task_asyncio.return_value = Response(
        status_code=202, content=b"", headers={}, parsed=mock_task_run
    )

    result = await workflows_service.start_task("test-task", {"input": "data"})

    assert isinstance(result, AwaitableTaskRun)
    assert result.id == "trn-test123"
    mock_create_task_asyncio.assert_called_once()


@pytest.mark.asyncio
async def test_start_task_omits_idempotency_key_when_not_given(
    mock_create_task_asyncio, workflows_service, mock_task_run
):
    mock_create_task_asyncio.return_value = Response(
        status_code=202, content=b"", headers={}, parsed=mock_task_run
    )

    await workflows_service.start_task("test-task", {"input": "data"})

    body = mock_create_task_asyncio.call_args.kwargs["body"]
    assert "idempotencyKey" not in body.to_dict()


@pytest.mark.asyncio
async def test_start_task_sends_idempotency_key(
    mock_create_task_asyncio, workflows_service, mock_task_run
):
    mock_create_task_asyncio.return_value = Response(
        status_code=202, content=b"", headers={}, parsed=mock_task_run
    )

    await workflows_service.start_task(
        "test-task", {"input": "data"}, idempotency_key="order-42"
    )

    body = mock_create_task_asyncio.call_args.kwargs["body"]
    assert body.to_dict()["idempotencyKey"] == "order-42"


@pytest.mark.asyncio
async def test_run_task_sends_idempotency_key(
    mocker,
    mock_create_task_asyncio,
    workflows_service,
    mock_task_run,
    mock_task_run_details,
):
    mock_create_task_asyncio.return_value = Response(
        status_code=202, content=b"", headers={}, parsed=mock_task_run
    )
    mocker.patch.object(
        AwaitableTaskRun,
        "_wait_for_completion",
        new_callable=mocker.AsyncMock,
        return_value=mock_task_run_details,
    )

    await workflows_service.run_task(
        "test-task", {"input": "data"}, idempotency_key="order-42"
    )

    body = mock_create_task_asyncio.call_args.kwargs["body"]
    assert body.idempotency_key == "order-42"


@pytest.mark.asyncio
async def test_start_task_failure(mock_create_task_asyncio, workflows_service):
    """Test task start failure."""

    error = Error(message="Task creation failed")
    mock_create_task_asyncio.return_value = Response(
        status_code=400, content=b"", headers={}, parsed=error
    )

    with pytest.raises(ClientError, match="create task failed: Task creation failed"):
        await workflows_service.start_task("test-task", {"input": "data"})


@pytest.mark.asyncio
async def test_run_task_returns_task_run_details(
    mocker,
    mock_create_task_asyncio,
    workflows_service,
    mock_task_run,
    mock_task_run_details,
):
    """Test that run_task starts a task and waits for completion."""
    mock_create_task_asyncio.return_value = Response(
        status_code=202, content=b"", headers={}, parsed=mock_task_run
    )
    mocker.patch.object(
        AwaitableTaskRun,
        "_wait_for_completion",
        new_callable=mocker.AsyncMock,
        return_value=mock_task_run_details,
    )

    result = await workflows_service.run_task("test-task", {"input": "data"})

    assert isinstance(result, TaskRunDetails)
    assert result.id == "trn-test123"
    assert result.status.value == TaskRunStatus.COMPLETED


@pytest.mark.asyncio
async def test_run_task_failure(mock_create_task_asyncio, workflows_service):
    """Test that run_task propagates errors from start_task."""
    error = Error(message="Task creation failed")
    mock_create_task_asyncio.return_value = Response(
        status_code=400, content=b"", headers={}, parsed=error
    )

    with pytest.raises(ClientError, match="create task failed: Task creation failed"):
        await workflows_service.run_task("test-task", {"input": "data"})


@pytest.mark.asyncio
async def test_get_task_run_success(
    mock_get_task_run_asyncio, workflows_service, mock_task_run_details
):
    """Test successful task run retrieval."""
    mock_get_task_run_asyncio.return_value = Response(
        status_code=200, content=b"", headers={}, parsed=mock_task_run_details
    )

    result = await workflows_service.get_task_run("trn-test123")

    assert result.id == "trn-test123"
    assert result.status.value == TaskRunStatus.COMPLETED
    mock_get_task_run_asyncio.assert_called_once_with(
        client=workflows_service.client.internal, task_run_id="trn-test123"
    )


@pytest.mark.asyncio
async def test_get_task_run_failure(mock_get_task_run_asyncio, workflows_service):
    """Test task run retrieval failure."""
    error = Error(message="Task not found")
    mock_get_task_run_asyncio.return_value = Response(
        status_code=400, content=b"", headers={}, parsed=error
    )

    with pytest.raises(ClientError, match="get task run failed: Task not found"):
        await workflows_service.get_task_run("trn-test123")


@pytest.mark.asyncio
async def test_cancel_task_run_success(mock_cancel_task_run_asyncio, workflows_service):
    """Test successful task run cancellation."""
    mock_cancel_task_run_asyncio.return_value = Response(
        status_code=204, content=b"", headers={}, parsed=None
    )

    await workflows_service.cancel_task_run("trn-test123")

    mock_cancel_task_run_asyncio.assert_called_once_with(
        client=workflows_service.client.internal, task_run_id="trn-test123"
    )


@pytest.mark.asyncio
async def test_cancel_task_run_failure(mock_cancel_task_run_asyncio, workflows_service):
    """Test task run cancellation failure."""
    error = Error(message="Cannot cancel task")
    mock_cancel_task_run_asyncio.return_value = Response(
        status_code=400, content=b"", headers={}, parsed=error
    )

    with pytest.raises(ClientError, match="cancel task run failed: Cannot cancel task"):
        await workflows_service.cancel_task_run("trn-test123")


@pytest.mark.asyncio
async def test_list_task_runs_success(
    mocker, mock_list_task_runs_asyncio, workflows_service, mock_task_run
):
    """Test successful task runs listing."""
    task_runs = [mock_task_run]
    mock_list_task_runs_asyncio.return_value = Response(
        status_code=200, content=b"", headers={}, parsed=task_runs
    )

    params = ListTaskRunsParams(limit=5, owner_id="test-owner")
    result = await workflows_service.list_task_runs(params)

    assert len(result) == 1
    assert result[0].id == "trn-test123"
    mock_list_task_runs_asyncio.assert_called_once_with(
        client=workflows_service.client.internal,
        limit=5,
        cursor=mocker.ANY,
        owner_id="test-owner",
    )


@pytest.fixture
def mock_workflows_service(mocker, client):
    """Create a mock workflows service."""
    return mocker.Mock(spec=WorkflowsService, client=client)


@pytest.fixture
def awaitable_task_run(mock_task_run, mock_workflows_service):
    """Create an AwaitableTaskRun instance."""
    return AwaitableTaskRun(mock_task_run, mock_workflows_service)


def test_task_run_properties(awaitable_task_run):
    """Test AwaitableTaskRun properties."""
    assert awaitable_task_run.id == "trn-test123"
    assert awaitable_task_run.status == TaskRunStatus.RUNNING


@pytest.mark.parametrize(
    "status,expected",
    [
        (TaskRunStatus.RUNNING, False),
        (TaskRunStatus.COMPLETED, True),
        (TaskRunStatus.FAILED, True),
        (TaskRunStatus.CANCELED, True),
    ],
)
def test_is_terminal_status(mock_task_run, mock_workflows_service, status, expected):
    """Test terminal status detection."""
    mock_task_run.status = status
    awaitable_task_run = AwaitableTaskRun(mock_task_run, mock_workflows_service)
    assert awaitable_task_run.is_terminal_status() == expected


@pytest.mark.asyncio
async def test_await_already_completed_task(
    mocker, mock_task_run, mock_workflows_service, mock_task_run_details
):
    """Test awaiting an already completed task."""
    # Set task as completed
    mock_task_run.status = TaskRunStatus.COMPLETED
    awaitable_task_run = AwaitableTaskRun(mock_task_run, mock_workflows_service)

    # Mock the get_task_run call
    mock_workflows_service.get_task_run = mocker.AsyncMock(
        return_value=mock_task_run_details
    )

    result = await awaitable_task_run

    assert result.id == "trn-test123"
    assert result.status.value == TaskRunStatus.COMPLETED
    mock_workflows_service.get_task_run.assert_called_once_with("trn-test123")


@pytest.fixture
def mock_httpx_stream(mocker):
    """Mock httpx2.AsyncClient to return a controllable SSE stream.

    Returns a list that tests populate with bytes chunks before calling
    task_run_events(). The mock wires up the nested async context managers
    (AsyncClient → stream → response.aiter_bytes).
    """
    chunks: list[bytes] = []

    async def aiter_bytes():
        for chunk in chunks:
            yield chunk

    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.headers = {}
    mock_response.aiter_bytes = aiter_bytes

    stream_cm = mocker.AsyncMock()
    stream_cm.__aenter__.return_value = mock_response

    mock_http_client = mocker.Mock()
    mock_http_client.stream.return_value = stream_cm

    client_cm = mocker.AsyncMock()
    client_cm.__aenter__.return_value = mock_http_client

    mocker.patch("render.client.workflows.httpx2.AsyncClient", return_value=client_cm)

    return chunks, mock_response


@pytest.mark.asyncio
async def test_task_run_events_yields_events(workflows_service, mock_httpx_stream):
    """Test that task_run_events streams and yields TaskRunDetails."""
    chunks, _ = mock_httpx_stream

    details = TaskRunDetails(
        id="trn-test123",
        task_id="tsk-test123",
        status=TaskRunStatus.COMPLETED,
        results=[42],
        input_=[],
        parent_task_run_id=None,
        root_task_run_id=None,
        retries=0,
        attempts=[],
    )
    sse_payload = json.dumps(details.to_dict()).encode()
    chunks.append(b"event: task.completed\ndata: " + sse_payload + b"\n\n")

    events = []
    async for event in workflows_service.task_run_events(["trn-test123"]):
        events.append(event)

    assert len(events) == 1
    assert events[0].id == "trn-test123"
    assert events[0].status.value == TaskRunStatus.COMPLETED


@pytest.mark.asyncio
async def test_task_run_events_raises_on_http_error(
    workflows_service, mock_httpx_stream
):
    """Test that task_run_events raises on HTTP errors."""
    _, mock_response = mock_httpx_stream

    mock_response.status_code = 500
    mock_response.text = "Internal Server Error"
    mock_response.json.return_value = {"message": "Internal Server Error"}

    with pytest.raises(ServerError):
        async for _ in workflows_service.task_run_events(["trn-test123"]):
            pass


# Flow runs


def new_flow_run(**overrides) -> FlowRun:
    """Build a FlowRun, overriding only the fields a test cares about."""
    fields: dict[str, Any] = {
        "id": "frn-test123",
        "flow_id": "flw-test123",
        "status": FlowRunStatus.PENDING,
    }
    fields.update(overrides)
    return FlowRun(**fields)


def new_flow_run_details(**overrides) -> FlowRunDetails:
    """Build a FlowRunDetails, overriding only the fields a test cares about."""
    fields: dict[str, Any] = {
        "id": "frn-test123",
        "flow_id": "flw-test123",
        "status": FlowRunStatus.SUCCEEDED,
        "input_": [42],
        "results": [84],
        "attempts": [],
    }
    fields.update(overrides)
    return FlowRunDetails(**fields)


def ok(parsed, status_code=200) -> Response:
    return Response(status_code=status_code, content=b"", headers={}, parsed=parsed)


@pytest.fixture
def mock_start_flow_run_asyncio(mocker):
    return mocker.patch(
        "render.public_api.api.workflow_flows.start_flow_run.asyncio_detailed"
    )


@pytest.fixture
def mock_get_flow_run_asyncio(mocker):
    return mocker.patch(
        "render.public_api.api.workflow_flows.get_flow_run.asyncio_detailed"
    )


@pytest.fixture
def mock_cancel_flow_run_asyncio(mocker):
    return mocker.patch(
        "render.public_api.api.workflow_flows.cancel_flow_run.asyncio_detailed"
    )


@pytest.fixture
def mock_list_flow_runs_asyncio(mocker):
    return mocker.patch(
        "render.public_api.api.workflow_flows.list_flow_runs.asyncio_detailed"
    )


@pytest.mark.asyncio
async def test_start_flow_success(mock_start_flow_run_asyncio, workflows_service):
    mock_start_flow_run_asyncio.return_value = ok(new_flow_run(), status_code=202)

    result = await workflows_service.start_flow(
        "wf/flow", [42], idempotency_key="order-42"
    )

    assert result.id == "frn-test123"
    body = mock_start_flow_run_asyncio.call_args.kwargs["body"]
    assert body.to_dict() == {
        "flow": "wf/flow",
        "input": [42],
        "idempotencyKey": "order-42",
    }


@pytest.mark.asyncio
async def test_run_flow_polls_until_the_run_finishes(
    monkeypatch,
    mock_start_flow_run_asyncio,
    mock_get_flow_run_asyncio,
    workflows_service,
):
    monkeypatch.setattr(_flow_wait, "INITIAL_INTERVAL_SECONDS", 0)
    mock_start_flow_run_asyncio.return_value = ok(new_flow_run(), status_code=202)
    mock_get_flow_run_asyncio.side_effect = [
        ok(new_flow_run_details(status=FlowRunStatus.RUNNING)),
        ok(new_flow_run_details(status=FlowRunStatus.SUCCEEDED)),
    ]

    result = await workflows_service.run_flow(
        "wf/flow", [42], idempotency_key="order-42"
    )

    assert result.status == FlowRunStatus.SUCCEEDED
    assert result.results == [84]
    body = mock_start_flow_run_asyncio.call_args.kwargs["body"]
    assert body.to_dict()["idempotencyKey"] == "order-42"
    assert mock_get_flow_run_asyncio.call_count == 2
    mock_get_flow_run_asyncio.assert_called_with(
        client=workflows_service.client.internal, flow_run_id="frn-test123"
    )


@pytest.mark.asyncio
async def test_run_flow_raises_when_the_run_fails(
    mock_start_flow_run_asyncio, mock_get_flow_run_asyncio, workflows_service
):
    mock_start_flow_run_asyncio.return_value = ok(new_flow_run(), status_code=202)
    mock_get_flow_run_asyncio.return_value = ok(
        new_flow_run_details(status=FlowRunStatus.FAILED, error="boom")
    )

    with pytest.raises(FlowRunError, match="failed: boom") as exc_info:
        await workflows_service.run_flow("wf/flow", [42])

    assert exc_info.value.flow_run_id == "frn-test123"


@pytest.mark.asyncio
async def test_get_flow_run_success(mock_get_flow_run_asyncio, workflows_service):
    mock_get_flow_run_asyncio.return_value = ok(new_flow_run_details())

    result = await workflows_service.get_flow_run("frn-test123")

    assert result.id == "frn-test123"
    mock_get_flow_run_asyncio.assert_called_once_with(
        client=workflows_service.client.internal, flow_run_id="frn-test123"
    )


@pytest.mark.asyncio
async def test_cancel_flow_run_success(mock_cancel_flow_run_asyncio, workflows_service):
    mock_cancel_flow_run_asyncio.return_value = ok(None, status_code=204)

    await workflows_service.cancel_flow_run("frn-test123")

    mock_cancel_flow_run_asyncio.assert_called_once_with(
        client=workflows_service.client.internal, flow_run_id="frn-test123"
    )


@pytest.mark.asyncio
async def test_list_flow_runs_success(mock_list_flow_runs_asyncio, workflows_service):
    mock_list_flow_runs_asyncio.return_value = ok(
        [FlowRunWithCursor(flow_run=new_flow_run(), cursor="c1")]
    )

    result = await workflows_service.list_flow_runs(
        ListFlowRunsParams(limit=5, status=["running"])
    )

    assert [r.flow_run.id for r in result] == ["frn-test123"]
    mock_list_flow_runs_asyncio.assert_called_once_with(
        client=workflows_service.client.internal,
        limit=5,
        cursor=UNSET,
        flow_slug=UNSET,
        flow_id=UNSET,
        status=[FlowRunStatus.RUNNING],
        owner_id=UNSET,
        workflow_version_id=UNSET,
        workflow_id=UNSET,
    )


@pytest.mark.parametrize(
    "endpoint,call,message",
    [
        (
            "start_flow_run",
            lambda svc: svc.start_flow("wf/flow", [42]),
            "start flow run failed: nope",
        ),
        (
            "get_flow_run",
            lambda svc: svc.get_flow_run("frn-test123"),
            "get flow run failed: nope",
        ),
        (
            "cancel_flow_run",
            lambda svc: svc.cancel_flow_run("frn-test123"),
            "cancel flow run failed: nope",
        ),
        (
            "list_flow_runs",
            lambda svc: svc.list_flow_runs(),
            "list flow runs failed: nope",
        ),
    ],
)
@pytest.mark.asyncio
async def test_flow_run_api_errors(mocker, workflows_service, endpoint, call, message):
    mocker.patch(
        f"render.public_api.api.workflow_flows.{endpoint}.asyncio_detailed",
        return_value=ok(Error(message="nope"), status_code=400),
    )

    with pytest.raises(ClientError, match=message):
        await call(workflows_service)
