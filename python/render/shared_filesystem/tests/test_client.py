import json

import httpx2
import pytest

from render.client.errors import ClientError, RenderError
from render.public_api.client import AuthenticatedClient
from render.shared_filesystem.client import SharedFilesystemClient
from render.shared_filesystem.client_sync import (
    SyncSharedFilesystemClient,
)

SHARED_FILESYSTEM_JSON = {
    "id": "sfs-abc",
    "ownerId": "tea-test",
    "name": "data",
    "region": "oregon",
    "createdAt": "2026-10-22T18:30:00Z",
}


def _internal(handler):
    return AuthenticatedClient(
        base_url="https://api.test/v1",
        token="test-token",
        httpx_args={"transport": httpx2.MockTransport(handler)},
    )


@pytest.mark.asyncio
async def test_list_returns_filesystems():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["owner_id"] = request.url.params.get_list("ownerId")
        body = [SHARED_FILESYSTEM_JSON]
        return httpx2.Response(200, json=body)

    client = SharedFilesystemClient(_internal(handler), default_owner_id="tea-test")
    filesystems = await client.list()

    assert captured["method"] == "GET"
    assert captured["path"] == "/v1/shared-filesystems"
    assert captured["owner_id"] == ["tea-test"]
    assert len(filesystems) == 1
    fs = filesystems[0]
    assert fs.id == "sfs-abc"
    assert fs.owner_id == "tea-test"
    assert fs.name == "data"
    assert fs.region == "oregon"
    assert fs.created_at.isoformat() == "2026-10-22T18:30:00+00:00"


@pytest.mark.asyncio
async def test_list_uses_an_explicit_owner_id():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["owner_id"] = request.url.params.get_list("ownerId")
        return httpx2.Response(200, json=[])

    client = SharedFilesystemClient(_internal(handler), default_owner_id="tea-test")
    assert await client.list(owner_id="tea-other") == []
    assert captured["owner_id"] == ["tea-other"]


@pytest.mark.asyncio
async def test_list_requires_an_owner_id():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("no request expected")

    client = SharedFilesystemClient(_internal(handler))
    with pytest.raises(RenderError, match="owner_id is required"):
        await client.list()


@pytest.mark.asyncio
async def test_list_raises_on_api_error():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "not found"})

    client = SharedFilesystemClient(_internal(handler), default_owner_id="tea-test")
    with pytest.raises(ClientError):
        await client.list()


def test_sync_list_returns_filesystems():
    def handler(request: httpx2.Request) -> httpx2.Response:
        body = [SHARED_FILESYSTEM_JSON]
        return httpx2.Response(200, json=body)

    client = SyncSharedFilesystemClient(_internal(handler), default_owner_id="tea-test")
    assert [fs.name for fs in client.list()] == ["data"]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [201, 200])
async def test_create_returns_the_filesystem(status):
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content)
        return httpx2.Response(status, json=SHARED_FILESYSTEM_JSON)

    client = SharedFilesystemClient(_internal(handler), default_owner_id="tea-test")
    fs = await client.create("data")

    assert captured["method"] == "POST"
    assert captured["path"] == "/v1/shared-filesystems"
    assert captured["body"] == {"ownerId": "tea-test", "name": "data"}
    assert fs.id == "sfs-abc"
    assert fs.name == "data"
    assert fs.region == "oregon"


@pytest.mark.asyncio
async def test_create_uses_an_explicit_owner_id():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json=SHARED_FILESYSTEM_JSON)

    client = SharedFilesystemClient(_internal(handler), default_owner_id="tea-test")
    await client.create("data", owner_id="tea-other")
    assert captured["body"] == {"ownerId": "tea-other", "name": "data"}


@pytest.mark.asyncio
async def test_create_requires_an_owner_id():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("no request expected")

    client = SharedFilesystemClient(_internal(handler))
    with pytest.raises(RenderError, match="owner_id is required"):
        await client.create("data")


@pytest.mark.asyncio
async def test_create_raises_409_for_a_name_in_another_region():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            409, json={"message": "shared filesystem exists in a different region"}
        )

    client = SharedFilesystemClient(_internal(handler), default_owner_id="tea-test")
    with pytest.raises(ClientError) as exc_info:
        await client.create("data")
    assert exc_info.value.status_code == 409


def test_sync_create_returns_the_filesystem():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(201, json=SHARED_FILESYSTEM_JSON)

    client = SyncSharedFilesystemClient(_internal(handler), default_owner_id="tea-test")
    assert client.create("data").id == "sfs-abc"
