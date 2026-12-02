# Auto-generated sync version. Do not edit — run scripts/unasync.py instead.

"""High-level client for managing Render shared filesystems."""

from __future__ import annotations

from typing import TYPE_CHECKING

from render.client.errors import RenderError
from render.shared_filesystem.api_sync import SyncSharedFilesystemApi
from render.shared_filesystem.types import SharedFilesystem

if TYPE_CHECKING:
    from render.public_api.client import AuthenticatedClient, Client

# Aliased at module scope so annotations in the class body resolve the
# builtin list, not the SyncSharedFilesystemClient.list method that shadows it.
_SharedFilesystemList = list[SharedFilesystem]


class SyncSharedFilesystemClient:
    """High-level client for managing Render shared filesystems.

    A shared filesystem is created the first time a sandbox mounts its name;
    see the shared_filesystems parameter of SyncSandboxClient.create.

    Shared filesystems are currently in alpha and the API is subject to change.
    """

    def __init__(
        self,
        client: AuthenticatedClient | Client,
        default_owner_id: str | None = None,
    ):
        self.client = client
        self.api = SyncSharedFilesystemApi(client)
        self._default_owner_id = default_owner_id

    def list(self, *, owner_id: str | None = None) -> _SharedFilesystemList:
        """Lists the shared filesystems in the workspace.

        owner_id defaults to the client's workspace.

        Raises:
            RenderError: No owner_id is given and the client has no default.
        """
        resolved = owner_id or self._default_owner_id
        if not resolved:
            raise RenderError(
                "owner_id is required. Provide it as a parameter or set the RENDER_WORKSPACE_ID environment variable."
            )
        return self.api.list(resolved)
