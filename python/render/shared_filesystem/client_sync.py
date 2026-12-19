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

    Shared filesystems can be created explicitly through this client, or they
    are created automatically by name the first time a sandbox mounts one (see
    the shared_filesystems parameter of SyncSandboxClient.create).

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
        return self.api.list(self._resolve_owner_id(owner_id))

    def create(self, name: str, *, owner_id: str | None = None) -> SharedFilesystem:
        """Creates a shared filesystem with the given name in the workspace.

        This call is idempotent, so subsequent creates with the same name will
        return the existing filesystem with that name.

        owner_id defaults to the client's workspace.

        Raises:
            RenderError: No owner_id is given and the client has no default.

        """
        return self.api.create(self._resolve_owner_id(owner_id), name)

    def delete(self, shared_filesystem_id: str) -> None:
        """
        Deletes a shared filesystem and its data

        Once deleted, the shared filesystem name is immediately available for reuse. Shared
        filesystems that are in-use can't be deleted.

        Note: Any sandbox runtime snapshots that had the shared filesystem mounted will no longer be
        able to be restored once the shared filesystem is deleted.

        Raises:
            - SharedFilesystemNotFoundError if the shared filesystem could not be found.
            - SharedFilesystemInUseError if the shared filesystem is currently in use.
        """
        self.api.delete(shared_filesystem_id)

    def _resolve_owner_id(self, owner_id: str | None) -> str:
        resolved = owner_id or self._default_owner_id
        if not resolved:
            raise RenderError(
                "owner_id is required. Provide it as a parameter or set the RENDER_WORKSPACE_ID environment variable."
            )
        return resolved
