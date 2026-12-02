# Auto-generated sync version. Do not edit — run scripts/unasync.py instead.

"""Typed wrapper over the generated public_api shared filesystem endpoints."""

from __future__ import annotations

from typing import TYPE_CHECKING

from render.client.errors import RenderError
from render.client.util_sync import handle_http_errors
from render.public_api.api.shared_filesystems import list_shared_filesystems
from render.public_api.models.error import Error
from render.public_api.models.shared_filesystem import (
    SharedFilesystem as GeneratedSharedFilesystem,
)
from render.public_api.types import Response
from render.shared_filesystem.types import SharedFilesystem

if TYPE_CHECKING:
    from render.public_api.client import AuthenticatedClient, Client

# Aliased at module scope so annotations in the class body resolve the
# builtin list, not the SyncSharedFilesystemApi.list method that shadows it.
_GeneratedSharedFilesystemList = list[GeneratedSharedFilesystem]
_SharedFilesystemList = list[SharedFilesystem]


def _to_shared_filesystem(model: GeneratedSharedFilesystem) -> SharedFilesystem:
    return SharedFilesystem(
        id=model.id,
        owner_id=model.owner_id,
        name=model.name,
        region=model.region,
        created_at=model.created_at,
    )


class SyncSharedFilesystemApi:
    def __init__(self, client: AuthenticatedClient | Client):
        self.client = client

    def list(self, owner_id: str) -> _SharedFilesystemList:
        response = self._list_api_call(owner_id)
        parsed = response.parsed
        if not isinstance(parsed, list):
            raise RenderError(
                "Failed to list shared filesystems: unexpected response type"
            )
        return [_to_shared_filesystem(item) for item in parsed]

    @handle_http_errors("list shared filesystems")
    def _list_api_call(
        self, owner_id: str
    ) -> Response[Error | _GeneratedSharedFilesystemList]:
        return list_shared_filesystems.sync_detailed(
            client=self.client,
            owner_id=owner_id,
        )
