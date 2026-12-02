"""Unified REST API client for Render services."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from render.client import Client
    from render.client.workflows_sync import SyncWorkflowsService
    from render.experimental.experimental_sync import SyncExperimentalService
    from render.sandbox.client_sync import SyncSandboxClient
    from render.shared_filesystem.client_sync import SyncSharedFilesystemClient


class Render:
    """
    Unified REST API client for all Render services.

    This is the primary entry point for interacting with Render's APIs
    from synchronous code (Flask, Django, scripts, etc.).

    For async/await support, use the ``RenderAsync`` class instead.

    Example:
        render = Render()  # Uses RENDER_API_KEY from environment

        # Run a task and wait for the result
        result = render.workflows.run_task("my-workflow/my_task", [42])

        # Or start a task for fire-and-forget / deferred polling
        task_run = render.workflows.start_task("my-workflow/my_task", [5])
        # Later: result = render.workflows.get_task_run(task_run.id)
    """

    _client: Client

    def __init__(
        self,
        *,
        token: str | None = None,
        base_url: str = "https://api.render.com",
        owner_id: str | None = None,
        region: str | None = None,
    ) -> None:
        """
        Initialize the Render SDK.

        Args:
            token: API token. If not provided, uses RENDER_API_KEY env var.
            base_url: API base URL (rarely needed).
            owner_id: Default owner ID for object storage. If not provided,
                     uses RENDER_WORKSPACE_ID env var.
            region: Default region for object storage. If not provided,
                   uses RENDER_REGION env var.
        """
        from render.client import Client
        from render.client.workflows_sync import SyncWorkflowsService
        from render.experimental.experimental_sync import SyncExperimentalService
        from render.sandbox.client_sync import SyncSandboxClient
        from render.shared_filesystem.client_sync import SyncSharedFilesystemClient

        self._client = Client(
            token=token, base_url=base_url, owner_id=owner_id, region=region
        )
        self._workflows = SyncWorkflowsService(self._client)
        self._sandboxes = SyncSandboxClient(
            self._client.internal,
            default_owner_id=self._client.owner_id,
            default_region=self._client.region,
        )
        self._shared_filesystems = SyncSharedFilesystemClient(
            self._client.internal,
            default_owner_id=self._client.owner_id,
        )
        self._experimental = SyncExperimentalService(self._client)

    @property
    def client(self) -> Client:
        """
        Access to the underlying API client.

        Use this for fine-grained control or advanced use cases.
        """
        return self._client

    @property
    def workflows(self) -> SyncWorkflowsService:
        """REST API for workflow operations (run tasks, get status)."""
        return self._workflows

    @property
    def sandboxes(self) -> SyncSandboxClient:
        """API for creating and managing sandboxes."""
        return self._sandboxes

    @property
    def shared_filesystems(self) -> SyncSharedFilesystemClient:
        """API for managing the workspace's shared filesystems.

        Shared filesystems are currently in alpha and the API is subject to change.
        """
        return self._shared_filesystems

    @property
    def experimental(self) -> SyncExperimentalService:
        """Experimental APIs including object storage."""
        return self._experimental
