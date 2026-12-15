"""Workflows service

This module provides the WorkflowsService class for workflow-related API operations.
"""

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

import httpx2

from render.client import _flow_wait
from render.client._requests import (
    list_flow_runs_query,
    run_task_body,
    start_flow_run_body,
)
from render.client.errors import RenderError, TaskRunError
from render.client.sse import parse_stream
from render.client.types import (
    FlowData,
    FlowRun,
    FlowRunDetails,
    FlowSlug,
    ListFlowRunsParams,
    ListTaskRunsParams,
    TaskData,
    TaskRun,
    TaskRunDetails,
    TaskRunStatusValues,
    TaskSlug,
)
from render.client.util import (
    handle_http_error,
    handle_http_errors,
    handle_httpx_exception,
    retry_with_backoff,
)
from render.public_api.api.workflow_flows import (
    cancel_flow_run,
    get_flow_run,
    list_flow_runs,
    start_flow_run,
)
from render.public_api.api.workflow_tasks import (
    cancel_task_run,
    create_task,
    get_task_run,
    list_task_runs,
)
from render.public_api.api.workflow_tasks.stream_task_runs_events import (
    _get_kwargs,
)
from render.public_api.models.error import Error
from render.public_api.models.flow_run_with_cursor import FlowRunWithCursor
from render.public_api.models.task_run_with_cursor import TaskRunWithCursor
from render.public_api.types import UNSET, Response
from render.version import get_user_agent

if TYPE_CHECKING:
    from render.client.client import Client


class AwaitableTaskRun:
    """TaskRun with awaitable functionality for waiting on completion.

    This class wraps a TaskRun and makes it awaitable, so you can use:
    `result = await task_run`
    """

    def __init__(self, task_run: TaskRun, workflows_service: "WorkflowsService"):
        self.task_run = task_run
        self.workflows_service = workflows_service
        self._details: TaskRunDetails | None = None

    @property
    def id(self) -> str:
        """Get the task run ID."""
        return self.task_run.id

    @property
    def status(self) -> str:
        """Get the current task run status."""
        return self.task_run.status.value

    def is_terminal_status(self) -> bool:
        """Check if the task run is in a terminal state."""
        return self.status in (
            TaskRunStatusValues.COMPLETED,
            TaskRunStatusValues.SUCCEEDED,
            TaskRunStatusValues.FAILED,
            TaskRunStatusValues.CANCELED,
        )

    def __await__(self):
        """Make AwaitableTaskRun awaitable directly."""
        return self._wait_for_completion().__await__()

    async def _wait_for_completion(self) -> TaskRunDetails:
        """Internal method to wait for task completion.

        Returns:
            TaskRunDetails: The final task run details

        Raises:
            RenderError: If the task run completed with no event
            TaskRunError: If the task run fails with an error
            ClientError: For 4xx client errors when polling task status
            ServerError: For 5xx server errors and network failures
            TimeoutError: If requests time out while polling
        """
        # If already completed, get current details and return
        if self.is_terminal_status():
            self._details = await self.workflows_service.get_task_run(self.id)
            return self._details

        return await retry_with_backoff(
            self._task_run_completed_with_sse,
            max_retries=4,
            poll_interval=1.0,
            backoff_factor=2.0,
            exempted_exceptions=(TaskRunError,),
        )

    async def _task_run_completed_with_sse(self) -> TaskRunDetails:
        async for event in self.workflows_service.task_run_events([self.id]):
            if event and event.id == self.id:
                # Update our internal state
                self._details = event

                if event.error:
                    raise TaskRunError(event.error)

                return event

        raise RenderError("Task run completed with no event")


class WorkflowsService:
    """Service for workflow-related API operations.

    This class provides methods for running tasks and flows, getting run
    details, canceling runs, and listing runs.
    """

    def __init__(self, client: "Client"):
        self.client = client

    async def task_run_events(
        self,
        task_run_ids: list[str],
    ) -> AsyncIterator[TaskRunDetails]:
        """Stream task run events via SSE.

        Args:
            task_run_ids: List of task run IDs to stream events for

        Yields:
            TaskRunDetails: Task run event updates

        Raises:
            TimeoutError: For timeout-related errors
            ClientError: For other client-side errors
            ServerError: For connection errors that might indicate server issues
        """
        kwargs = _get_kwargs(task_run_ids=task_run_ids)

        timeout = httpx2.Timeout(
            connect=5.0, write=5.0, read=None, pool=None
        )  # These can be long lived
        async with httpx2.AsyncClient(timeout=timeout) as http_client:
            headers = kwargs.get("headers", {})
            headers.update(
                {
                    "Accept": "text/event-stream",
                    "Cache-Control": "no-cache",
                    "User-Agent": get_user_agent(),
                }
            )
            if self.client.token:
                headers["Authorization"] = f"Bearer {self.client.token}"

            url = f"{self.client.internal._base_url}{kwargs['url']}"

            try:
                async with http_client.stream(
                    method=kwargs["method"],
                    url=url,
                    params=kwargs.get("params", {}),
                    headers=headers,
                ) as response:
                    handle_http_error(response, "SSE stream")

                    async for event in parse_stream(response.aiter_bytes()):
                        yield event

            except httpx2.RequestError as e:
                handle_httpx_exception(e, "SSE connection")

    async def start_task(
        self,
        task_slug: TaskSlug,
        input_data: TaskData,
        *,
        idempotency_key: str | None = None,
    ) -> AwaitableTaskRun:
        """Start a task and return an awaitable task run without waiting for completion.

        The returned AwaitableTaskRun provides the task run ID immediately.
        To wait for the result, await it:

            task_run = await workflows.start_task("my-workflow/task", [42])
            print(task_run.id)        # available immediately
            result = await task_run    # opens connection, waits for completion

        For fire-and-forget, simply discard the task run.

        This corresponds to POST /task-runs in the API.

        Args:
            task_slug: The task slug (workflow-slug/task-name)
            input_data: The input data for the task. Can be either:
                - A list for positional arguments: [arg1, arg2, arg3]
                - A dict for named parameters: {"param1": value1, "param2": value2}
            idempotency_key: Optional client-generated key that makes this call safe
                to retry. Repeating a call with the same key within 24 hours returns
                the task run the first call started instead of starting another one.

        Returns:
            AwaitableTaskRun: A task run that can be awaited for the result

        Raises:
            ClientError: For 4xx client errors (invalid task, malformed input, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If the request times out
        """
        details = (
            await self._create_task_api_call(
                task_slug, input_data, idempotency_key=idempotency_key
            )
        ).parsed
        # The 202 body is a TaskRunDetails, a superset of TaskRun.
        return AwaitableTaskRun(TaskRun.from_dict(details.to_dict()), self)

    async def run_task(
        self,
        task_slug: TaskSlug,
        input_data: TaskData,
        *,
        idempotency_key: str | None = None,
    ) -> TaskRunDetails:
        """Start a task and wait for it to complete, returning the result.

        This is a convenience wrapper around start_task() that additionally
        waits for the task to complete.

        Args:
            task_slug: The task slug (workflow-slug/task-name)
            input_data: The input data for the task. Can be either:
                - A list for positional arguments: [arg1, arg2, arg3]
                - A dict for named parameters: {"param1": value1, "param2": value2}
            idempotency_key: Optional client-generated key that makes this call safe
                to retry. Repeating a call with the same key within 24 hours returns
                the task run the first call started instead of starting another one.

        Returns:
            TaskRunDetails: The completed task run details

        Raises:
            ClientError: For 4xx client errors (invalid task, malformed input, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If the request times out
            TaskRunError: If the task run fails with an error
        """
        task_run = await self.start_task(
            task_slug, input_data, idempotency_key=idempotency_key
        )
        return await task_run

    @handle_http_errors("create task")
    async def _create_task_api_call(
        self,
        task_slug: TaskSlug,
        input_data: TaskData,
        *,
        idempotency_key: str | None = None,
    ) -> Response[Error | TaskRunDetails]:
        """Internal method to make the create task API call."""
        run_task = run_task_body(task_slug, input_data, idempotency_key)

        # Make the API call
        return await create_task.asyncio_detailed(
            client=self.client.internal,
            body=run_task,
        )

    async def get_task_run(self, task_run_id: str) -> TaskRunDetails:
        """Get details about a specific task run.

        This corresponds to GET /task-runs/{taskRunId} in the API.

        Args:
            task_run_id: The ID of the task run to retrieve

        Returns:
            TaskRunDetails: The task run details

        Raises:
            ClientError: For 4xx client errors (task not found, invalid ID, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If the request times out
        """
        return (await self._get_task_run_api_call(task_run_id)).parsed

    @handle_http_errors("get task run")
    async def _get_task_run_api_call(
        self, task_run_id: str
    ) -> Response[Error | TaskRunDetails]:
        """Internal method to make the get task run API call."""
        return await get_task_run.asyncio_detailed(
            client=self.client.internal,
            task_run_id=task_run_id,
        )

    async def cancel_task_run(self, task_run_id: str) -> None:
        """Cancel a running task.

        This corresponds to DELETE /task-runs/{taskRunId} in the API.

        Args:
            task_run_id: The ID of the task run to cancel

        Raises:
            ClientError: For 4xx client errors (task not found, already completed, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If the request times out
        """
        await self._cancel_task_run_api_call(task_run_id)

        # cancel_task_run returns None on success (204 status)
        # Error objects will be handled by the decorator

    @handle_http_errors("cancel task run")
    async def _cancel_task_run_api_call(
        self, task_run_id: str
    ) -> Response[Any | Error]:
        """Internal method to make the cancel task run API call."""
        return await cancel_task_run.asyncio_detailed(
            client=self.client.internal,
            task_run_id=task_run_id,
        )

    async def list_task_runs(
        self,
        params: ListTaskRunsParams | None = None,
    ) -> list[TaskRunWithCursor]:
        """List task runs with optional filtering.

        This corresponds to GET /task-runs in the API.

        Args:
            params: Optional parameters for filtering the results

        Returns:
            list[TaskRunWithCursor]: List of task runs with cursor info

        Raises:
            ClientError: For 4xx client errors (invalid parameters, unauthorized, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If the request times out
        """
        return (await self._list_task_runs_api_call(params)).parsed

    @handle_http_errors("list task runs")
    async def _list_task_runs_api_call(
        self, params: ListTaskRunsParams | None = None
    ) -> Response[Error | list[TaskRunWithCursor]]:
        """Internal method to make the list task runs API call."""
        # Convert params to API parameters
        limit = params.limit if params and params.limit is not None else UNSET
        cursor = params.cursor if params and params.cursor is not None else UNSET
        owner_id = params.owner_id if params and params.owner_id is not None else UNSET

        return await list_task_runs.asyncio_detailed(
            client=self.client.internal,
            limit=limit,
            cursor=cursor,
            owner_id=owner_id,
        )

    async def start_flow(
        self,
        flow_slug: FlowSlug,
        input_data: FlowData,
        *,
        idempotency_key: str | None = None,
    ) -> FlowRun:
        """Start a flow and return the flow run without waiting for completion.

        Use get_flow_run() with the returned flow run's ID to check its status.

        This corresponds to POST /flow-runs in the API.

        Args:
            flow_slug: The flow slug (workflow-slug/flow-name). Append :version
                to run a specific version; otherwise the latest version runs.
            input_data: The input data for the flow. Can be either:
                - A list for positional arguments: [arg1, arg2, arg3]
                - A dict for named parameters: {"param1": value1, "param2": value2}
            idempotency_key: Optional client-generated key that makes this call safe
                to retry. Repeating a call with the same key within 24 hours returns
                the flow run the first call started instead of starting another one.

        Returns:
            FlowRun: The created flow run

        Raises:
            ClientError: For 4xx client errors (invalid flow, malformed input, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If the request times out
        """
        return (
            await self._start_flow_run_api_call(
                flow_slug, input_data, idempotency_key=idempotency_key
            )
        ).parsed

    async def run_flow(
        self,
        flow_slug: FlowSlug,
        input_data: FlowData,
        *,
        idempotency_key: str | None = None,
    ) -> FlowRunDetails:
        """Start a flow and wait for it to finish, returning the result.

        This is a convenience wrapper around start_flow() that additionally
        polls get_flow_run() until the flow run succeeds, fails, or is
        canceled. The delay between checks starts at 1 second and doubles
        after each check, up to 60 seconds. A paused flow run keeps
        being polled until it resumes and finishes. A check that fails with a
        server error, rate limit, or request timeout is retried, up to 5 in a
        row.

        Args:
            flow_slug: The flow slug (workflow-slug/flow-name). Append :version
                to run a specific version; otherwise the latest version runs.
            input_data: The input data for the flow. Can be either:
                - A list for positional arguments: [arg1, arg2, arg3]
                - A dict for named parameters: {"param1": value1, "param2": value2}
            idempotency_key: Optional client-generated key that makes this call safe
                to retry. Repeating a call with the same key within 24 hours returns
                the flow run the first call started instead of starting another one.

        Returns:
            FlowRunDetails: The details of the succeeded flow run

        Raises:
            FlowRunError: If the flow run fails or is canceled
            ClientError: For 4xx client errors (invalid flow, malformed input, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If a request times out
        """
        flow_run = await self.start_flow(
            flow_slug, input_data, idempotency_key=idempotency_key
        )
        return await _flow_wait.await_flow_run(lambda: self.get_flow_run(flow_run.id))

    @handle_http_errors("start flow run")
    async def _start_flow_run_api_call(
        self,
        flow_slug: FlowSlug,
        input_data: FlowData,
        *,
        idempotency_key: str | None = None,
    ) -> Response[Error | FlowRun]:
        """Internal method to make the start flow run API call."""
        return await start_flow_run.asyncio_detailed(
            client=self.client.internal,
            body=start_flow_run_body(flow_slug, input_data, idempotency_key),
        )

    async def get_flow_run(self, flow_run_id: str) -> FlowRunDetails:
        """Get details about a specific flow run.

        This corresponds to GET /flow-runs/{flowRunId} in the API.

        Args:
            flow_run_id: The ID of the flow run to retrieve

        Returns:
            FlowRunDetails: The flow run details

        Raises:
            ClientError: For 4xx client errors (flow run not found, invalid ID, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If the request times out
        """
        return (await self._get_flow_run_api_call(flow_run_id)).parsed

    @handle_http_errors("get flow run")
    async def _get_flow_run_api_call(
        self, flow_run_id: str
    ) -> Response[Error | FlowRunDetails]:
        """Internal method to make the get flow run API call."""
        return await get_flow_run.asyncio_detailed(
            client=self.client.internal,
            flow_run_id=flow_run_id,
        )

    async def cancel_flow_run(self, flow_run_id: str) -> None:
        """Cancel a running flow.

        This corresponds to DELETE /flow-runs/{flowRunId} in the API.

        Args:
            flow_run_id: The ID of the flow run to cancel

        Raises:
            ClientError: For 4xx client errors (flow run not found, already
                completed, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If the request times out
        """
        await self._cancel_flow_run_api_call(flow_run_id)

    @handle_http_errors("cancel flow run")
    async def _cancel_flow_run_api_call(
        self, flow_run_id: str
    ) -> Response[Any | Error]:
        """Internal method to make the cancel flow run API call."""
        return await cancel_flow_run.asyncio_detailed(
            client=self.client.internal,
            flow_run_id=flow_run_id,
        )

    async def list_flow_runs(
        self,
        params: ListFlowRunsParams | None = None,
    ) -> list[FlowRunWithCursor]:
        """List flow runs with optional filtering.

        This corresponds to GET /flow-runs in the API.

        Args:
            params: Optional parameters for filtering the results

        Returns:
            list[FlowRunWithCursor]: List of flow runs with cursor info

        Raises:
            ClientError: For 4xx client errors (invalid parameters, unauthorized, etc.)
            ServerError: For 5xx server errors and network failures
            TimeoutError: If the request times out
        """
        return (await self._list_flow_runs_api_call(params)).parsed

    @handle_http_errors("list flow runs")
    async def _list_flow_runs_api_call(
        self, params: ListFlowRunsParams | None = None
    ) -> Response[Error | list[FlowRunWithCursor]]:
        """Internal method to make the list flow runs API call."""
        return await list_flow_runs.asyncio_detailed(
            client=self.client.internal,
            **list_flow_runs_query(params),
        )
