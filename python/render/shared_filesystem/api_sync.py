# Auto-generated sync version. Do not edit — run scripts/unasync.py instead.

"""Typed wrapper over the generated public_api shared filesystem endpoints."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from render.client.errors import RenderError
from render.client.util_sync import (
    error_context,
    handle_api_error,
    handle_http_errors,
    request_errors,
)
from render.public_api.api.shared_filesystems import (
    create_shared_filesystem,
    delete_shared_filesystem,
    list_shared_filesystems,
)
from render.public_api.models.error import Error
from render.public_api.models.shared_filesystem import (
    SharedFilesystem as GeneratedSharedFilesystem,
)
from render.public_api.models.shared_filesystem_post import SharedFilesystemPOST
from render.public_api.types import Response
from render.shared_filesystem.errors import (
    SharedFilesystemInUseError,
    SharedFilesystemNotFoundError,
)
from render.shared_filesystem.types import SharedFilesystem

if TYPE_CHECKING:
    from render.public_api.client import AuthenticatedClient, Client

# Aliased at module scope so annotations in the class body resolve the
# builtin list, not the SyncSharedFilesystemApi.list method that shadows it.
_GeneratedSharedFilesystemList = list[GeneratedSharedFilesystem]
_SharedFilesystemList = list[SharedFilesystem]

_SHARED_FILESYSTEM_IN_USE_CODE = "shared_filesystem_in_use"


def _to_shared_filesystem(model: GeneratedSharedFilesystem) -> SharedFilesystem:
    return SharedFilesystem(
        id=model.id,
        owner_id=model.owner_id,
        name=model.name,
        region=model.region,
        created_at=model.created_at,
    )


def _error_body(content: bytes) -> tuple[str | None, str | None]:
    try:
        payload = json.loads(content)
    except ValueError:
        return None, None
    if not isinstance(payload, dict):
        return None, None
    code = payload.get("code")
    message = payload.get("message")
    return (
        code if isinstance(code, str) else None,
        message if isinstance(message, str) else None,
    )


def _raise_for_delete_error(
    response: Response[Any], shared_filesystem_id: str, operation: str
) -> None:
    status_code = response.status_code
    if status_code < 400:
        return
    code, message = _error_body(response.content)
    if status_code == 404:
        raise SharedFilesystemNotFoundError(
            f"shared filesystem {shared_filesystem_id} not found",
            code=code,
            status_code=status_code,
            **error_context(response.headers),
        )
    if status_code == 409 and code == _SHARED_FILESYSTEM_IN_USE_CODE:
        failure = f"{operation} failed"
        if message:
            failure = f"{failure}: {message}"
        raise SharedFilesystemInUseError(
            failure,
            code=code,
            status_code=status_code,
            **error_context(response.headers),
        )
    handle_api_error(response, operation)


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

    def create(self, owner_id: str, name: str) -> SharedFilesystem:
        response = self._create_api_call(owner_id, name)
        parsed = response.parsed
        if not isinstance(parsed, GeneratedSharedFilesystem):
            raise RenderError(
                "Failed to create shared filesystem: unexpected response type"
            )
        return _to_shared_filesystem(parsed)

    def delete(self, shared_filesystem_id: str) -> None:
        with request_errors("delete shared filesystem"):
            response = delete_shared_filesystem.sync_detailed(
                shared_filesystem_id, client=self.client
            )
        _raise_for_delete_error(
            response, shared_filesystem_id, "delete shared filesystem"
        )

    @handle_http_errors("list shared filesystems")
    def _list_api_call(
        self, owner_id: str
    ) -> Response[Error | _GeneratedSharedFilesystemList]:
        return list_shared_filesystems.sync_detailed(
            client=self.client,
            owner_id=owner_id,
        )

    @handle_http_errors("create shared filesystem")
    def _create_api_call(
        self, owner_id: str, name: str
    ) -> Response[Error | GeneratedSharedFilesystem]:
        return create_shared_filesystem.sync_detailed(
            client=self.client,
            body=SharedFilesystemPOST(owner_id=owner_id, name=name),
        )
