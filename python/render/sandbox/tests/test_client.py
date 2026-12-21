import asyncio
import gzip
import io
import json
import os
import queue
import subprocess
import tarfile
from typing import cast

import httpx2
import pytest

from render.client.errors import (
    ClientError,
    RateLimit,
    RateLimitError,
    RenderError,
    ServerError,
)
from render.public_api.client import AuthenticatedClient
from render.public_api.models.error_code import ErrorCode
from render.sandbox.client import SandboxClient
from render.sandbox.errors import (
    SandboxEndedError,
    SandboxExecError,
    SandboxExecStreamError,
    SandboxGroupDefaultNotDeletableError,
    SandboxGroupSuspendedError,
    SandboxNotFoundError,
)
from render.sandbox.types import (
    EgressRule,
    NetworkPolicy,
    SandboxExecExit,
    SandboxExecOutput,
    SharedFilesystemMount,
)

SANDBOX_JSON = {
    "id": "sbx-abc",
    "status": "running",
    "plan": "2c-4g",
    "networkPolicy": {"type": "deny-all"},
    "region": "oregon",
    "timeoutSeconds": 300,
    "idleTimeoutSeconds": 900,
    "createdAt": "2026-07-17T00:00:00Z",
    "terminatedAt": None,
}

SANDBOX_GROUP_JSON = {
    "id": "sbg-abc",
    "ownerId": "tea-test",
    "name": "Default",
    "region": "oregon",
    "isDefault": True,
    "concurrencyLimit": 10,
    "environmentId": None,
    "createdAt": "2026-07-02T18:30:00Z",
    "updatedAt": "2026-07-02T18:30:00Z",
}

ENVIRONMENT_JSON = {
    "id": "evm-1",
    "name": "production",
    "projectId": "prj-1",
    "databasesIds": [],
    "redisIds": [],
    "serviceIds": [],
    "envGroupIds": [],
    "protectedStatus": "unprotected",
    "networkIsolationEnabled": False,
}


def _sandbox_client(handler, *, default_owner_id="tea-test"):
    transport = httpx2.MockTransport(handler)
    internal = AuthenticatedClient(
        base_url="https://api.test/v1",
        token="test-token",
        httpx_args={"transport": transport},
    )
    return SandboxClient(internal, default_owner_id=default_owner_id)


@pytest.mark.asyncio
async def test_create_sends_sandbox_post_and_returns_sandbox():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json=SANDBOX_JSON)

    client = _sandbox_client(handler)
    sandbox = await client.create(
        plan="2c-4g", timeout_seconds=300, idle_timeout_seconds=0
    )

    assert captured["method"] == "POST"
    assert captured["path"] == "/v1/sandboxes"
    assert captured["body"]["ownerId"] == "tea-test"
    assert captured["body"]["plan"] == "2c-4g"
    assert captured["body"]["timeoutSeconds"] == 300
    assert captured["body"]["idleTimeoutSeconds"] == 0
    assert "env" not in captured["body"]
    assert "networkPolicy" not in captured["body"]
    assert sandbox.id == "sbx-abc"
    assert sandbox.status == "running"
    assert sandbox.network_policy == NetworkPolicy(type="deny-all")
    assert sandbox.idle_timeout_seconds == 900
    assert sandbox.terminated_at is None


@pytest.mark.asyncio
@pytest.mark.parametrize("policy", ["allow-all", "deny-all"])
async def test_create_sends_network_policy_type(policy):
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(
            201, json={**SANDBOX_JSON, "networkPolicy": {"type": policy}}
        )

    client = _sandbox_client(handler)
    sandbox = await client.create(network_policy=policy)

    assert captured["body"]["networkPolicy"] == {"type": policy}
    assert sandbox.network_policy == NetworkPolicy(type=policy)


@pytest.mark.parametrize("policy", ["allow-all", "deny-all"])
def test_sync_create_sends_network_policy_type(policy):
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(
            201, json={**SANDBOX_JSON, "networkPolicy": {"type": policy}}
        )

    client = _sync_sandbox_client(handler)
    sandbox = client.create(network_policy=policy)

    assert captured["body"]["networkPolicy"] == {"type": policy}
    assert sandbox.network_policy == NetworkPolicy(type=policy)


UNKNOWN_PLAN = "32c-64g"


@pytest.mark.asyncio
async def test_create_passes_a_plan_unknown_to_the_sdk_through():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json={**SANDBOX_JSON, "plan": UNKNOWN_PLAN})

    client = _sandbox_client(handler)
    sandbox = await client.create(plan=UNKNOWN_PLAN)

    assert captured["body"]["plan"] == UNKNOWN_PLAN
    assert sandbox.plan == UNKNOWN_PLAN


def test_sync_create_passes_a_plan_unknown_to_the_sdk_through():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json={**SANDBOX_JSON, "plan": UNKNOWN_PLAN})

    client = _sync_sandbox_client(handler)
    sandbox = client.create(plan=UNKNOWN_PLAN)

    assert captured["body"]["plan"] == UNKNOWN_PLAN
    assert sandbox.plan == UNKNOWN_PLAN


@pytest.mark.asyncio
async def test_create_sends_the_name_and_returns_it():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json={**SANDBOX_JSON, "name": "my-agent"})

    client = _sandbox_client(handler)
    sandbox = await client.create(name="my-agent")

    assert captured["body"]["name"] == "my-agent"
    assert sandbox.name == "my-agent"


@pytest.mark.asyncio
async def test_create_omits_the_name_when_none_is_given():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json=SANDBOX_JSON)

    client = _sandbox_client(handler)
    sandbox = await client.create()

    assert "name" not in captured["body"]
    assert sandbox.name is None


def test_sync_create_sends_the_name_and_returns_it():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json={**SANDBOX_JSON, "name": "my-agent"})

    client = _sync_sandbox_client(handler)
    sandbox = client.create(name="my-agent")

    assert captured["body"]["name"] == "my-agent"
    assert sandbox.name == "my-agent"


@pytest.mark.asyncio
async def test_create_sends_env_in_post_body():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json=SANDBOX_JSON)

    client = _sandbox_client(handler)
    await client.create(env={"FOO": "bar", "BAZ": "qux"})

    assert captured["body"]["env"] == {"FOO": "bar", "BAZ": "qux"}


@pytest.mark.asyncio
async def test_create_sends_shared_filesystems_and_returns_them():
    captured = {}
    mounts = [
        {"name": "data", "mountPath": "/data", "readOnly": True},
        {"name": "results", "mountPath": "/results"},
    ]

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json={**SANDBOX_JSON, "sharedFilesystems": mounts})

    client = _sandbox_client(handler)
    filesystems = [
        SharedFilesystemMount(name="data", mount_path="/data", read_only=True),
        SharedFilesystemMount(name="results", mount_path="/results"),
    ]
    sandbox = await client.create(shared_filesystems=filesystems)

    assert captured["body"]["sharedFilesystems"] == mounts
    assert sandbox.shared_filesystems == filesystems
    assert sandbox.shared_filesystems[1].read_only is False


@pytest.mark.asyncio
async def test_create_omits_shared_filesystems_by_default():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json=SANDBOX_JSON)

    client = _sandbox_client(handler)
    sandbox = await client.create()

    assert "sharedFilesystems" not in captured["body"]
    assert sandbox.shared_filesystems == []


@pytest.mark.asyncio
async def test_create_sends_network_policy_type_shorthand():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json=SANDBOX_JSON)

    client = _sandbox_client(handler)
    await client.create(network_policy="deny-all")

    assert captured["body"]["networkPolicy"] == {"type": "deny-all"}


@pytest.mark.asyncio
async def test_create_sends_allow_list_rules_and_returns_them():
    captured = {}
    allow_list_json = {
        **SANDBOX_JSON,
        "networkPolicy": {
            "type": "allow-list",
            "rules": [
                {"domain": "pypi.org", "protocol": "https"},
                {"domain": "*.github.com", "protocol": "https"},
            ],
        },
    }

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json=allow_list_json)

    client = _sandbox_client(handler)
    sandbox = await client.create(
        network_policy=NetworkPolicy(
            type="allow-list",
            rules=[EgressRule(domain="pypi.org"), EgressRule(domain="*.github.com")],
        )
    )

    assert captured["body"]["networkPolicy"] == {
        "type": "allow-list",
        "rules": [
            {"domain": "pypi.org", "protocol": "https"},
            {"domain": "*.github.com", "protocol": "https"},
        ],
    }
    assert sandbox.network_policy == NetworkPolicy(
        type="allow-list",
        rules=[EgressRule(domain="pypi.org"), EgressRule(domain="*.github.com")],
    )


@pytest.mark.asyncio
async def test_create_requires_owner_id():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("handler should not be reached")

    client = _sandbox_client(handler, default_owner_id=None)
    with pytest.raises(RenderError):
        await client.create()


@pytest.mark.asyncio
async def test_from_id_returns_sandbox():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["path"] = request.url.path
        captured["query"] = dict(request.url.params)
        return httpx2.Response(200, json=SANDBOX_JSON)

    client = _sandbox_client(handler)
    sandbox = await client.from_id("sbx-abc")

    assert captured["path"] == "/v1/sandboxes/sbx-abc"
    assert captured["query"]["ownerId"] == "tea-test"
    assert sandbox.id == "sbx-abc"


@pytest.mark.asyncio
async def test_from_id_raises_not_found_on_404():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "not found"})

    client = _sandbox_client(handler)
    with pytest.raises(SandboxNotFoundError):
        await client.from_id("sbx-missing")


@pytest.mark.asyncio
async def test_list_returns_sandboxes_and_cursor():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["path"] = request.url.path
        captured["query"] = dict(request.url.params)
        captured["status_values"] = request.url.params.get_list("status")
        body = [
            {"sandbox": SANDBOX_JSON, "cursor": "cur-1"},
            {"sandbox": {**SANDBOX_JSON, "id": "sbx-def"}, "cursor": "cur-2"},
        ]
        return httpx2.Response(200, json=body)

    client = _sandbox_client(handler)
    page = await client.list(status="running", limit=50)

    assert captured["path"] == "/v1/sandboxes"
    assert captured["query"]["ownerId"] == "tea-test"
    assert captured["status_values"] == ["running"]
    assert captured["query"]["limit"] == "50"
    assert [s.id for s in page.sandboxes] == ["sbx-abc", "sbx-def"]
    assert page.next_cursor == "cur-2"


@pytest.mark.asyncio
async def test_list_filters_by_name_and_returns_every_match():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["query"] = dict(request.url.params)
        named = {**SANDBOX_JSON, "name": "my-agent"}
        body = [
            {"sandbox": named, "cursor": "cur-1"},
            {"sandbox": {**named, "id": "sbx-def"}, "cursor": "cur-2"},
        ]
        return httpx2.Response(200, json=body)

    client = _sandbox_client(handler)
    page = await client.list(name="my-agent")

    assert captured["query"]["name"] == "my-agent"
    assert [(s.id, s.name) for s in page.sandboxes] == [
        ("sbx-abc", "my-agent"),
        ("sbx-def", "my-agent"),
    ]


@pytest.mark.asyncio
async def test_list_empty_has_no_cursor():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=[])

    client = _sandbox_client(handler)
    page = await client.list()
    assert page.sandboxes == []
    assert page.next_cursor is None


@pytest.mark.asyncio
async def test_list_sends_one_status_query_param_per_value():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["status"] = request.url.params.get_list("status")
        return httpx2.Response(200, json=[])

    client = _sandbox_client(handler)
    await client.list(status=["running", "creating"])

    assert captured["status"] == ["running", "creating"]


@pytest.mark.asyncio
async def test_list_sends_a_single_status_string_as_one_value():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["status"] = request.url.params.get_list("status")
        return httpx2.Response(200, json=[])

    client = _sandbox_client(handler)
    await client.list(status="running")

    assert captured["status"] == ["running"]


@pytest.mark.asyncio
async def test_list_omits_status_when_no_filter_is_given():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["query"] = dict(request.url.params)
        return httpx2.Response(200, json=[])

    client = _sandbox_client(handler)

    await client.list()
    assert "status" not in captured["query"]

    await client.list(status=[])
    assert "status" not in captured["query"]


@pytest.mark.asyncio
async def test_list_rejects_an_unknown_status():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("handler should not be reached")

    client = _sandbox_client(handler)

    with pytest.raises(ValueError, match="bogus"):
        await client.list(status=["running", "bogus"])

    with pytest.raises(ValueError, match="bogus"):
        await client.list(status="bogus")


@pytest.mark.asyncio
async def test_list_groups_returns_groups_and_cursor():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["owner_id"] = request.url.params.get_list("ownerId")
        body = [{"sandboxGroup": SANDBOX_GROUP_JSON, "cursor": "cur-1"}]
        return httpx2.Response(200, json=body)

    client = _sandbox_client(handler)
    page = await client.list_groups()

    assert captured["method"] == "GET"
    assert captured["path"] == "/v1/sandbox-groups"
    assert captured["owner_id"] == ["tea-test"]

    group = page.groups[0]
    assert group.id == "sbg-abc"
    assert group.owner_id == "tea-test"
    assert group.name == "Default"
    assert group.region == "oregon"
    assert group.is_default is True
    assert group.concurrency_limit == 10
    assert group.environment_id is None
    assert group.created_at.isoformat() == "2026-07-02T18:30:00+00:00"
    assert group.updated_at.isoformat() == "2026-07-02T18:30:00+00:00"
    assert page.next_cursor == "cur-1"


@pytest.mark.asyncio
async def test_list_groups_uses_an_explicit_owner_id():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["owner_id"] = request.url.params.get_list("ownerId")
        return httpx2.Response(200, json=[])

    client = _sandbox_client(handler)
    await client.list_groups(owner_id="tea-other")

    assert captured["owner_id"] == ["tea-other"]


@pytest.mark.asyncio
async def test_list_groups_empty_has_no_cursor():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=[])

    client = _sandbox_client(handler)
    page = await client.list_groups()

    assert page.groups == []
    assert page.next_cursor is None


@pytest.mark.asyncio
async def test_list_groups_requires_owner_id():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("handler should not be reached")

    client = _sandbox_client(handler, default_owner_id=None)
    with pytest.raises(RenderError):
        await client.list_groups()


@pytest.mark.asyncio
async def test_list_groups_raises_client_error_on_404():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "workspace not found"})

    client = _sandbox_client(handler)
    with pytest.raises(ClientError, match="workspace not found"):
        await client.list_groups()


@pytest.mark.asyncio
async def test_list_groups_reads_a_set_environment_id():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        group = {**SANDBOX_GROUP_JSON, "environmentId": "evm-1"}
        return httpx2.Response(200, json=[{"sandboxGroup": group, "cursor": "cur-1"}])

    client = _sandbox_client(handler)
    page = await client.list_groups()

    assert page.groups[0].environment_id == "evm-1"


@pytest.mark.asyncio
async def test_list_groups_treats_an_omitted_environment_id_as_none():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        group = {k: v for k, v in SANDBOX_GROUP_JSON.items() if k != "environmentId"}
        return httpx2.Response(200, json=[{"sandboxGroup": group, "cursor": "cur-1"}])

    client = _sandbox_client(handler)
    page = await client.list_groups()

    assert page.groups[0].environment_id is None


def _sync_sandbox_client(handler, *, default_owner_id="tea-test"):
    from render.sandbox.client_sync import SyncSandboxClient

    internal = AuthenticatedClient(
        base_url="https://api.test/v1",
        token="test-token",
        httpx_args={"transport": httpx2.MockTransport(handler)},
    )
    return SyncSandboxClient(internal, default_owner_id=default_owner_id)


def test_sync_list_sends_one_status_query_param_per_value():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["status"] = request.url.params.get_list("status")
        return httpx2.Response(200, json=[{"sandbox": SANDBOX_JSON, "cursor": "cur-1"}])

    client = _sync_sandbox_client(handler)
    page = client.list(status=["running", "suspended"])

    assert captured["status"] == ["running", "suspended"]
    assert [s.id for s in page.sandboxes] == ["sbx-abc"]
    assert page.next_cursor == "cur-1"


def test_sync_list_sends_a_single_status_string_as_one_value():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["status"] = request.url.params.get_list("status")
        return httpx2.Response(200, json=[])

    client = _sync_sandbox_client(handler)
    client.list(status="running")

    assert captured["status"] == ["running"]


def test_sync_list_omits_status_when_no_filter_is_given():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["query"] = dict(request.url.params)
        return httpx2.Response(200, json=[])

    client = _sync_sandbox_client(handler)

    client.list()
    assert "status" not in captured["query"]

    client.list(status=[])
    assert "status" not in captured["query"]


def test_sync_list_rejects_an_unknown_status():
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("handler should not be reached")

    client = _sync_sandbox_client(handler)

    with pytest.raises(ValueError, match="bogus"):
        client.list(status=["running", "bogus"])

    with pytest.raises(ValueError, match="bogus"):
        client.list(status="bogus")


def test_sync_list_groups_returns_groups_and_cursor():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["path"] = request.url.path
        captured["owner_id"] = request.url.params.get_list("ownerId")
        body = [{"sandboxGroup": SANDBOX_GROUP_JSON, "cursor": "cur-1"}]
        return httpx2.Response(200, json=body)

    client = _sync_sandbox_client(handler)
    page = client.list_groups()

    assert captured["path"] == "/v1/sandbox-groups"
    assert captured["owner_id"] == ["tea-test"]
    assert [g.id for g in page.groups] == ["sbg-abc"]
    assert page.next_cursor == "cur-1"


def test_sync_list_groups_empty_has_no_cursor():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=[])

    client = _sync_sandbox_client(handler)
    page = client.list_groups()

    assert page.groups == []
    assert page.next_cursor is None


def test_sync_list_groups_requires_owner_id():
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("handler should not be reached")

    client = _sync_sandbox_client(handler, default_owner_id=None)
    with pytest.raises(RenderError):
        client.list_groups()


@pytest.mark.asyncio
async def test_terminate_posts_to_terminate_and_returns_none():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["query"] = dict(request.url.params)
        return httpx2.Response(204)

    client = _sandbox_client(handler)
    result = await client.terminate("sbx-abc")

    assert captured["method"] == "POST"
    assert captured["path"] == "/v1/sandboxes/sbx-abc/terminate"
    assert captured["query"]["ownerId"] == "tea-test"
    assert result is None


@pytest.mark.asyncio
async def test_terminate_raises_not_found_on_404():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "not found"})

    client = _sandbox_client(handler)
    with pytest.raises(SandboxNotFoundError):
        await client.terminate("sbx-missing")


@pytest.mark.asyncio
async def test_suspend_posts_to_suspend_and_returns_none():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["query"] = dict(request.url.params)
        return httpx2.Response(202)

    client = _sandbox_client(handler)
    result = await client.suspend("sbx-abc")

    assert captured["method"] == "POST"
    assert captured["path"] == "/v1/sandboxes/sbx-abc/suspend"
    assert captured["query"]["ownerId"] == "tea-test"
    assert result is None


def test_sync_suspend_posts_to_suspend_and_returns_none():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["path"] = request.url.path
        return httpx2.Response(202)

    client = _sync_sandbox_client(handler)
    assert client.suspend("sbx-abc") is None
    assert captured["path"] == "/v1/sandboxes/sbx-abc/suspend"


@pytest.mark.asyncio
async def test_suspend_raises_client_error_with_code_when_sandbox_not_running():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            409,
            json={"message": "sandbox is not running", "code": "sandbox_not_running"},
        )

    client = _sandbox_client(handler)
    with pytest.raises(ClientError, match="sandbox is not running") as excinfo:
        await client.suspend("sbx-abc")

    assert type(excinfo.value) is ClientError
    assert excinfo.value.code == "sandbox_not_running"
    assert excinfo.value.status_code == 409


@pytest.mark.asyncio
async def test_suspend_raises_not_found_on_404():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "not found"})

    client = _sandbox_client(handler)
    with pytest.raises(SandboxNotFoundError):
        await client.suspend("sbx-missing")


CONNECT_JSON = {
    "executionId": "exc-1",
    "token": "run-token-xyz",
    "uri": "https://proxy.test/runs/stream",
    "method": "POST",
    "expiresAt": "2026-07-21T00:05:00Z",
}


async def _collect(agen):
    return [event async for event in agen]


async def _noop_handler(request: httpx2.Request) -> httpx2.Response:
    raise AssertionError("the API client should not be called in this test")


def _exit_handler(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(
        200,
        content=b'event: exit\ndata: {"exit_code":0}\n\n',
        headers={"content-type": "text/event-stream"},
    )


def _patch_proxy(mocker, handler):
    """Patch the httpx2.AsyncClient that exec builds for proxy calls."""
    return mocker.patch(
        "render.sandbox.api.httpx2.AsyncClient",
        return_value=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )


@pytest.mark.asyncio
async def test_create_warms_the_connect_host(mocker):
    warmed: asyncio.Queue[str] = asyncio.Queue()

    async def api_handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            201, json={**SANDBOX_JSON, "connectHost": "sbx-abc.sandbox.test"}
        )

    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        warmed.put_nowait(str(request.url))
        return httpx2.Response(204)

    client = _sandbox_client(api_handler)
    # Build the API client before patching httpx2.AsyncClient, which it also uses.
    client.client.get_async_httpx_client()
    # Exec sends its requests with the proxy client, so the warm-up must use it
    # too for exec to reuse the connection.
    _patch_proxy(mocker, proxy_handler)

    await client.create()

    url = await asyncio.wait_for(warmed.get(), timeout=5)
    assert url == "https://sbx-abc.sandbox.test/warmup"


def test_sync_create_warms_the_connect_host(mocker):
    warmed: queue.Queue[str] = queue.Queue()

    def api_handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            201, json={**SANDBOX_JSON, "connectHost": "sbx-abc.sandbox.test"}
        )

    def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        warmed.put_nowait(str(request.url))
        return httpx2.Response(204)

    client = _sync_sandbox_client(api_handler)
    # Build the API client before patching httpx2.Client, which it also uses.
    client.api.client.get_httpx_client()
    mocker.patch(
        "render.sandbox.api_sync.httpx2.Client",
        return_value=httpx2.Client(transport=httpx2.MockTransport(proxy_handler)),
    )

    client.create()

    assert warmed.get(timeout=5) == "https://sbx-abc.sandbox.test/warmup"


def test_proxy_client_is_rebuilt_for_a_new_event_loop():
    """create warms the proxy client in the caller's loop, and a later
    asyncio.run must not reuse connections bound to that closed loop."""
    client = _sandbox_client(_noop_handler)

    async def proxy() -> httpx2.AsyncClient:
        return client.api._proxy()

    assert asyncio.run(proxy()) is not asyncio.run(proxy())


@pytest.mark.asyncio
async def test_mint_run_token_requests_the_token_endpoint():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["query"] = dict(request.url.params)
        captured["body"] = request.content
        return httpx2.Response(201, json=CONNECT_JSON)

    client = _sandbox_client(handler)
    connection = await client.api._mint_run_token("sbx-123", "tea-test", "stream")

    assert captured["method"] == "POST"
    assert captured["path"] == "/v1/sandboxes/sbx-123/runs/stream/token"
    assert captured["query"]["ownerId"] == "tea-test"
    assert captured["body"] == b""
    assert connection["token"] == "run-token-xyz"  # noqa: S105
    assert connection["uri"] == "https://proxy.test/runs/stream"


@pytest.mark.asyncio
async def test_exec_streams_from_the_proxy_uri(mocker):
    proxy = {}
    sse = (
        b'event: output\ndata: {"stream":"stdout","data":"hi\\n"}\n\n'
        b'event: output\ndata: {"stream":"stderr","data":"warn\\n"}\n\n'
        b'event: exit\ndata: {"exit_code":7}\n\n'
    )

    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        proxy["method"] = request.method
        proxy["url"] = str(request.url)
        proxy["auth"] = request.headers.get("authorization")
        proxy["accept"] = request.headers.get("accept")
        proxy["body"] = json.loads(request.content)
        return httpx2.Response(
            200, content=sse, headers={"content-type": "text/event-stream"}
        )

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api, "_mint_run_token", new=mocker.AsyncMock(return_value=CONNECT_JSON)
    )
    _patch_proxy(mocker, proxy_handler)

    events = await _collect(client.exec("sbx-123", "echo hi"))

    assert proxy["method"] == "POST"
    assert proxy["url"] == "https://proxy.test/runs/stream"
    assert proxy["auth"] == "Bearer run-token-xyz"
    assert proxy["accept"] == "text/event-stream"
    assert proxy["body"] == {"command": "echo hi"}
    assert events == [
        SandboxExecOutput(stream="stdout", data="hi\n"),
        SandboxExecOutput(stream="stderr", data="warn\n"),
        SandboxExecExit(exit_code=7),
    ]


@pytest.mark.asyncio
async def test_exec_error_event_raises_stream_error(mocker):
    sse = b'event: error\ndata: {"status":408,"message":"exec timed out"}\n\n'

    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200, content=sse, headers={"content-type": "text/event-stream"}
        )

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api, "_mint_run_token", new=mocker.AsyncMock(return_value=CONNECT_JSON)
    )
    _patch_proxy(mocker, proxy_handler)

    with pytest.raises(SandboxExecStreamError) as excinfo:
        await _collect(client.exec("sbx-123", "boom"))
    assert excinfo.value.status == 408
    assert excinfo.value.message == "exec timed out"


@pytest.mark.asyncio
async def test_exec_missing_terminal_event_raises(mocker):
    sse = b'event: output\ndata: {"stream":"stdout","data":"hi\\n"}\n\n'

    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200, content=sse, headers={"content-type": "text/event-stream"}
        )

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api, "_mint_run_token", new=mocker.AsyncMock(return_value=CONNECT_JSON)
    )
    _patch_proxy(mocker, proxy_handler)

    with pytest.raises(SandboxExecError):
        await _collect(client.exec("sbx-123", "hi"))


@pytest.mark.asyncio
async def test_exec_proxy_non_2xx_raises_client_error(mocker):
    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(400, text="sandbox not ready")

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api, "_mint_run_token", new=mocker.AsyncMock(return_value=CONNECT_JSON)
    )
    _patch_proxy(mocker, proxy_handler)

    with pytest.raises(ClientError):
        await _collect(client.exec("sbx-123", "hi"))


@pytest.mark.asyncio
async def test_exec_reuses_one_proxy_client_across_calls(mocker):
    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api, "_mint_run_token", new=mocker.AsyncMock(return_value=CONNECT_JSON)
    )
    build = _patch_proxy(mocker, _exit_handler)

    await _collect(client.exec("sbx-123", "true"))
    await _collect(client.exec("sbx-456", "true"))

    assert build.call_count == 1
    assert not build.return_value.is_closed


@pytest.mark.asyncio
async def test_exec_reads_the_body_to_the_end_before_yielding_exit(mocker):
    """httpx2 only reuses an HTTP/1.1 connection whose body was read to the
    end, and a caller may stop iterating at exit."""
    state = {"drained": False}

    async def body():
        yield b'event: exit\ndata: {"exit_code":0}\n\n'
        # Runs only when the reader asks for more after the exit event.
        state["drained"] = True

    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200, content=body(), headers={"content-type": "text/event-stream"}
        )

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api, "_mint_run_token", new=mocker.AsyncMock(return_value=CONNECT_JSON)
    )
    _patch_proxy(mocker, proxy_handler)

    async for event in client.exec("sbx-123", "true"):
        assert event == SandboxExecExit(exit_code=0)
        assert state["drained"]
        break


def test_sync_exec_reuses_one_proxy_client_across_calls(mocker):
    client = _sync_sandbox_client(_noop_handler)
    # Build the API client before patching httpx2.Client, which it also uses.
    client.api.client.get_httpx_client()
    mocker.patch.object(
        client.api, "_mint_run_token", new=mocker.Mock(return_value=CONNECT_JSON)
    )
    build = mocker.patch(
        "render.sandbox.api_sync.httpx2.Client",
        return_value=httpx2.Client(transport=httpx2.MockTransport(_exit_handler)),
    )

    list(client.exec("sbx-123", "true"))
    list(client.exec("sbx-456", "true"))

    assert build.call_count == 1
    assert not build.return_value.is_closed


@pytest.mark.asyncio
async def test_exec_mint_404_raises_not_found():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "not found"})

    client = _sandbox_client(handler)
    with pytest.raises(SandboxNotFoundError):
        await _collect(client.exec("sbx-missing", "hi"))


@pytest.mark.asyncio
async def test_exec_requires_owner_id():
    client = _sandbox_client(_noop_handler, default_owner_id=None)
    with pytest.raises(RenderError):
        await _collect(client.exec("sbx-123", "hi"))


def test_client_exposes_sandboxes(monkeypatch):
    monkeypatch.setenv("RENDER_API_KEY", "test-token")
    monkeypatch.setenv("RENDER_WORKSPACE_ID", "tea-default")
    monkeypatch.setenv("RENDER_REGION", "oregon")

    from render.client.client import Client

    client = Client()
    sandboxes = client.sandboxes
    assert isinstance(sandboxes, SandboxClient)
    assert sandboxes._default_owner_id == "tea-default"
    assert sandboxes._default_region == "oregon"


def test_sync_render_exposes_sandboxes(monkeypatch):
    monkeypatch.setenv("RENDER_API_KEY", "test-token")
    monkeypatch.setenv("RENDER_WORKSPACE_ID", "tea-default")

    from render import Render
    from render.sandbox.client_sync import SyncSandboxClient

    render = Render()
    sandboxes = render.sandboxes
    assert isinstance(sandboxes, SyncSandboxClient)
    assert sandboxes._default_owner_id == "tea-default"


@pytest.mark.asyncio
async def test_from_id_wraps_non_json_error_response():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, text="upstream boom")

    client = _sandbox_client(handler)
    with pytest.raises(RenderError):
        await client.from_id("sbx-abc")


@pytest.mark.asyncio
async def test_terminate_wraps_non_json_error_response():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, text="upstream boom")

    client = _sandbox_client(handler)
    with pytest.raises(RenderError):
        await client.terminate("sbx-abc")


@pytest.mark.asyncio
async def test_create_wraps_non_json_error_response():
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, text="upstream boom")

    client = _sandbox_client(handler)
    with pytest.raises(RenderError):
        await client.create()


def test_render_async_exposes_sandboxes():
    from render import RenderAsync

    render = RenderAsync(token="test")
    assert isinstance(render.sandboxes, SandboxClient)


FILES_CONNECT_JSON = {
    "token": "file-token-xyz",
    "uri": "https://proxy.test/files/upload",
    "method": "PUT",
    "expiresAt": "2026-07-21T00:05:00Z",
}


def _capture_upload(captured):
    async def handler(request: httpx2.Request) -> httpx2.Response:
        # The body is a stream; it has to be read before .content is available.
        captured["body"] = await request.aread()
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        return httpx2.Response(204)

    return handler


@pytest.mark.asyncio
async def test_mint_file_token_requests_the_files_token_endpoint():
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["query"] = dict(request.url.params)
        return httpx2.Response(201, json=FILES_CONNECT_JSON)

    client = _sandbox_client(handler)
    connection = await client.api._mint_file_token(
        "sbx-123", "tea-test", "upload", "/app/data"
    )

    assert captured["method"] == "POST"
    assert captured["path"] == "/v1/sandboxes/sbx-123/files/upload/token"
    assert captured["query"]["ownerId"] == "tea-test"
    assert captured["query"]["path"] == "/app/data"
    assert connection["token"] == "file-token-xyz"  # noqa: S105


@pytest.mark.asyncio
async def test_copy_to_file_puts_raw_bytes_with_a_length(mocker, tmp_path):
    source = tmp_path / "hello.txt"
    source.write_bytes(b"hello sandbox\n")
    captured = {}

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )
    _patch_proxy(mocker, _capture_upload(captured))

    await client.copy_to("sbx-123", source, "/app/hello.txt")

    assert captured["method"] == "PUT"
    assert captured["url"] == "https://proxy.test/files/upload"
    assert captured["headers"]["authorization"] == "Bearer file-token-xyz"
    assert captured["headers"]["content-type"] == "application/octet-stream"
    assert captured["headers"]["content-length"] == "14"
    assert "content-encoding" not in captured["headers"]
    # An explicit length has to win over httpx2's chunked default for an
    # iterator body, or the sandbox gets a body it cannot size.
    assert "transfer-encoding" not in captured["headers"]
    assert captured["body"] == b"hello sandbox\n"


@pytest.mark.asyncio
async def test_copy_to_directory_puts_a_gzipped_tar(mocker, tmp_path):
    (tmp_path / "a.txt").write_text("a\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("b\n")
    (tmp_path / "link.txt").symlink_to("sub/b.txt")
    captured = {}

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )
    _patch_proxy(mocker, _capture_upload(captured))

    await client.copy_to("sbx-123", tmp_path, "/app/tree")

    assert captured["headers"]["content-type"] == "application/x-tar"
    assert captured["headers"]["content-encoding"] == "gzip"
    # The archive's size is not known until it is produced.
    assert "content-length" not in captured["headers"]

    raw = gzip.decompress(captured["body"])
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        members = {member.name: member for member in tar.getmembers()}
    assert set(members) == {"a.txt", "sub", "sub/b.txt", "link.txt"}
    assert members["link.txt"].issym()


@pytest.mark.asyncio
async def test_copy_to_accepts_any_2xx(mocker, tmp_path):
    source = tmp_path / "hello.txt"
    source.write_text("hi\n")

    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        await request.aread()
        return httpx2.Response(200)

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )
    _patch_proxy(mocker, proxy_handler)

    await client.copy_to("sbx-123", source, "/app/hello.txt")


@pytest.mark.asyncio
async def test_copy_to_proxy_non_2xx_raises_client_error(mocker, tmp_path):
    source = tmp_path / "hello.txt"
    source.write_text("hi\n")

    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        await request.aread()
        return httpx2.Response(409, text="path is a directory")

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )
    _patch_proxy(mocker, proxy_handler)

    with pytest.raises(ClientError):
        await client.copy_to("sbx-123", source, "/app/hello.txt")


@pytest.mark.asyncio
async def test_copy_to_mint_404_raises_not_found(tmp_path):
    source = tmp_path / "hello.txt"
    source.write_text("hi\n")

    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "not found"})

    client = _sandbox_client(handler)
    with pytest.raises(SandboxNotFoundError):
        await client.copy_to("sbx-missing", source, "/app/hello.txt")


@pytest.mark.asyncio
async def test_copy_to_missing_local_path_never_mints_a_token(mocker, tmp_path):
    client = _sandbox_client(_noop_handler)
    mint = mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )

    with pytest.raises(FileNotFoundError):
        await client.copy_to("sbx-123", tmp_path / "absent.txt", "/app/absent.txt")
    mint.assert_not_called()


@pytest.mark.asyncio
async def test_copy_to_requires_owner_id(tmp_path):
    source = tmp_path / "hello.txt"
    source.write_text("hi\n")

    client = _sandbox_client(_noop_handler, default_owner_id=None)
    with pytest.raises(RenderError):
        await client.copy_to("sbx-123", source, "/app/hello.txt")


@pytest.mark.asyncio
async def test_copy_to_rejects_a_fifo_before_minting(mocker, tmp_path):
    fifo = tmp_path / "pipe"
    os.mkfifo(fifo)

    client = _sandbox_client(_noop_handler)
    mint = mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )

    # Opening a fifo with no writer would block the event loop forever.
    with pytest.raises(ValueError, match="not a file or directory"):
        await client.copy_to("sbx-123", fifo, "pipe")
    mint.assert_not_called()


@pytest.mark.asyncio
async def test_copy_to_normalizes_the_remote_path(mocker, tmp_path):
    source = tmp_path / "hello.txt"
    source.write_text("hi\n")
    captured = {}

    client = _sandbox_client(_noop_handler)
    mint = mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )
    _patch_proxy(mocker, _capture_upload(captured))

    # The sandbox rejects any path it would have to clean, so a trailing slash
    # or a redundant separator must not reach it.
    await client.copy_to("sbx-123", source, "workspace//data/")

    assert mint.await_args.args[3] == "workspace/data"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("remote_path", "cleaned"),
    [
        ("/app/dir/", "/app/dir"),
        ("/app/./data/../data.txt", "/app/data.txt"),
        ("//app/x", "/app/x"),
        ("///app/x", "/app/x"),
    ],
)
async def test_copy_to_cleans_the_remote_path(mocker, tmp_path, remote_path, cleaned):
    source = tmp_path / "hello.txt"
    source.write_text("hi\n")
    captured = {}

    client = _sandbox_client(_noop_handler)
    mint = mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )
    _patch_proxy(mocker, _capture_upload(captured))

    await client.copy_to("sbx-123", source, remote_path)

    assert mint.await_args.args[3] == cleaned


@pytest.mark.parametrize(
    ("remote_path", "cleaned"),
    [("/app/dir/", "/app/dir"), ("//app/x", "/app/x")],
)
def test_sync_copy_to_sends_a_clean_path_to_the_token_endpoint(
    tmp_path, remote_path, cleaned
):
    source = tmp_path / "hello.txt"
    source.write_text("hi\n")
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["path"] = request.url.params["path"]
        # Stop at the mint: only the path it was asked for matters here.
        return httpx2.Response(400, json={"message": "stop"})

    with pytest.raises(RenderError):
        _sync_sandbox_client(handler).copy_to("sbx-123", source, remote_path)

    assert captured["path"] == cleaned


@pytest.mark.asyncio
async def test_copy_to_closes_the_body_when_the_request_fails(mocker, tmp_path):
    (tmp_path / "a.txt").write_text("a\n")
    closed = []
    # Held so the generator cannot be finalized by garbage collection during
    # the test: `closed` then records only a close upload made itself.
    bodies = []

    async def _body():
        try:
            yield b"tar bytes"
        finally:
            closed.append(True)

    def tracked_archive(root):
        body = _body()
        bodies.append(body)
        return body

    mocker.patch("render.sandbox.api.aiter_tar_gzip", tracked_archive)

    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        # Take a chunk so the body is genuinely in flight, then fail the way a
        # dropped connection does mid-upload.
        stream = cast(httpx2.AsyncByteStream, request.stream)
        await stream.__aiter__().__anext__()
        raise httpx2.ConnectError("connection reset")

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )
    _patch_proxy(mocker, proxy_handler)

    with pytest.raises(RenderError):
        await client.copy_to("sbx-123", tmp_path, "tree")

    # A failed upload must not leave the archive producer parked on its body.
    # httpx2 happens to close it here too, so this guards the property rather
    # than upload's own close; it would catch httpx2 changing that.
    assert closed == [True]


@pytest.mark.asyncio
async def test_copy_to_rejects_an_empty_remote_path(mocker, tmp_path):
    source = tmp_path / "hello.txt"
    source.write_text("hi\n")

    client = _sandbox_client(_noop_handler)
    mint = mocker.patch.object(
        client.api,
        "_mint_file_token",
        new=mocker.AsyncMock(return_value=FILES_CONNECT_JSON),
    )

    # Normalizing "" would give ".", quietly targeting the home directory.
    with pytest.raises(ValueError, match="remote_path is required"):
        await client.copy_to("sbx-123", source, "")
    mint.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("rules", [[], [EgressRule(domain="pypi.org")]])
async def test_create_preserves_allow_list_rules_in_both_clients(rules):
    policy_json = {
        "type": "allow-list",
        "rules": [{"domain": r.domain, "protocol": "https"} for r in rules],
    }
    captured = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured.append(json.loads(request.content)["networkPolicy"])
        return httpx2.Response(201, json={**SANDBOX_JSON, "networkPolicy": policy_json})

    policy = NetworkPolicy(type="allow-list", rules=rules)
    asynchronous = await _sandbox_client(handler).create(network_policy=policy)
    synchronous = _sync_sandbox_client(handler).create(network_policy=policy)

    assert captured == [policy_json, policy_json]
    assert asynchronous.network_policy == policy
    assert synchronous.network_policy == policy


@pytest.mark.asyncio
@pytest.mark.parametrize("policy_type", ["allow-all", "deny-all"])
async def test_create_rejects_rules_for_other_policies_in_both_clients(policy_type):
    def handler(request: httpx2.Request) -> httpx2.Response:
        pytest.fail("invalid policies must be rejected before sending a request")

    policy = NetworkPolicy(type=policy_type, rules=[EgressRule(domain="pypi.org")])
    with pytest.raises(ValueError, match="rules are only allowed"):
        await _sandbox_client(handler).create(network_policy=policy)
    with pytest.raises(ValueError, match="rules are only allowed"):
        _sync_sandbox_client(handler).create(network_policy=policy)


@pytest.mark.asyncio
async def test_group_selection_and_pagination():
    captured = []

    async def handler(request):
        captured.append(request)
        if request.method == "POST":
            return httpx2.Response(
                201, json={**SANDBOX_JSON, "sandboxGroupId": "sbg-other"}
            )
        return httpx2.Response(200, json=[])

    client = _sandbox_client(handler)
    sandbox = await client.create(sandbox_group_id="sbg-other")
    assert sandbox.sandbox_group_id == "sbg-other"
    assert json.loads(captured[-1].content)["sandboxGroupId"] == "sbg-other"
    await client.list(sandbox_group_id="sbg-other", cursor="s1", limit=3)
    assert captured[-1].url.params["sandboxGroupId"] == "sbg-other"
    assert captured[-1].url.params["cursor"] == "s1"
    await client.list_groups(cursor="g1", limit=2)
    assert captured[-1].url.params["cursor"] == "g1"
    assert captured[-1].url.params["limit"] == "2"


@pytest.mark.asyncio
async def test_group_management_returns_effective_limit():
    captured = []

    async def handler(request):
        captured.append(request)
        return httpx2.Response(
            201 if request.method == "POST" else 200, json=SANDBOX_GROUP_JSON
        )

    client = _sandbox_client(handler)
    group = await client.create_group("agents")
    assert group.id == "sbg-abc"
    assert json.loads(captured[-1].content)["name"] == "agents"
    assert json.loads(captured[-1].content)["ownerId"] == "tea-test"
    assert (await client.get_group(group.id)).id == group.id
    assert captured[-1].url.path == "/v1/sandbox-groups/sbg-abc"
    updated = await client.update_group(group.id, concurrency_limit=200)
    assert json.loads(captured[-1].content) == {"concurrencyLimit": 200}
    assert updated.concurrency_limit == 10


def test_sync_group_selection_and_management():
    def handler(request):
        if request.url.path == "/v1/sandboxes":
            assert json.loads(request.content)["sandboxGroupId"] == "sbg-abc"
            return httpx2.Response(
                201, json={**SANDBOX_JSON, "sandboxGroupId": "sbg-abc"}
            )
        return httpx2.Response(
            201 if request.method == "POST" else 200, json=SANDBOX_GROUP_JSON
        )

    client = _sync_sandbox_client(handler)
    group = client.create_group("agents")
    assert client.create(sandbox_group_id=group.id).sandbox_group_id == group.id
    assert client.get_group(group.id).id == group.id
    assert client.update_group(group.id, concurrency_limit=200).concurrency_limit == 10


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("environment_id", "expected_body"),
    [
        (
            None,
            {
                "ownerId": "tea-test",
                "name": "agents",
            },
        ),
        (
            "evm-abc",
            {
                "ownerId": "tea-test",
                "name": "agents",
                "environmentId": "evm-abc",
            },
        ),
    ],
)
async def test_create_group_sends_environment_id(environment_id, expected_body):
    # arrange
    captured = {}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json=SANDBOX_GROUP_JSON)

    client = _sandbox_client(handler)

    # act
    await client.create_group("agents", environment_id=environment_id)

    # assert
    assert captured["body"] == expected_body


@pytest.mark.parametrize(
    ("environment_id", "expected_body"),
    [
        (
            None,
            {
                "ownerId": "tea-test",
                "name": "agents",
            },
        ),
        (
            "evm-abc",
            {
                "ownerId": "tea-test",
                "name": "agents",
                "environmentId": "evm-abc",
            },
        ),
    ],
)
def test_sync_create_group_sends_environment_id(environment_id, expected_body):
    # arrange
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(201, json=SANDBOX_GROUP_JSON)

    client = _sync_sandbox_client(handler)

    # act
    client.create_group("agents", environment_id=environment_id)

    # assert
    assert captured["body"] == expected_body


@pytest.mark.asyncio
async def test_delete_group_sends_delete():
    captured = []

    async def handler(request):
        captured.append(request)
        return httpx2.Response(204)

    client = _sandbox_client(handler)
    assert await client.delete_group("sbg-abc") is None

    assert captured[-1].method == "DELETE"
    assert captured[-1].url.path == "/v1/sandbox-groups/sbg-abc"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "error_type"),
    [
        ("default_sandbox_group_not_deletable", SandboxGroupDefaultNotDeletableError),
        ("sandbox_group_suspended", SandboxGroupSuspendedError),
    ],
)
async def test_delete_group_raises_a_typed_error_for_each_conflict_code(
    code, error_type
):
    async def handler(request):
        return httpx2.Response(409, json={"code": code, "message": "conflict"})

    client = _sandbox_client(handler)
    with pytest.raises(error_type, match="conflict") as exc:
        await client.delete_group("sbg-abc")
    assert exc.value.code == ErrorCode(code)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_delete_group_raises_client_error_for_an_unknown_conflict_code():
    async def handler(request):
        return httpx2.Response(409, json={"code": "other", "message": "conflict"})

    client = _sandbox_client(handler)
    with pytest.raises(ClientError) as exc:
        await client.delete_group("sbg-abc")
    assert type(exc.value) is ClientError


def test_sync_delete_group_raises_a_typed_error_for_the_default_group():
    captured = []

    def handler(request):
        captured.append(request)
        if request.url.path.endswith("sbg-default"):
            body = {"code": "default_sandbox_group_not_deletable", "message": "x"}
            return httpx2.Response(409, json=body)
        return httpx2.Response(204)

    client = _sync_sandbox_client(handler)
    assert client.delete_group("sbg-abc") is None
    assert captured[-1].method == "DELETE"
    with pytest.raises(SandboxGroupDefaultNotDeletableError):
        client.delete_group("sbg-default")


@pytest.mark.asyncio
async def test_set_default_group_returns_the_default_group():
    captured = []

    async def handler(request):
        captured.append(request)
        return httpx2.Response(200, json=SANDBOX_GROUP_JSON)

    client = _sandbox_client(handler)
    group = await client.set_default_group("sbg-abc")

    assert captured[-1].method == "POST"
    assert captured[-1].url.path == "/v1/sandbox-groups/sbg-abc/set-default"
    assert group.id == "sbg-abc"
    assert group.is_default is True


async def _copy_to_missing_sandbox(client, tmp_path):
    source = tmp_path / "hello.txt"
    source.write_text("hi")
    await client.copy_to("sbx-123", source, "/app/hello.txt")


_SUSPENDED_GROUP_CALLS = {
    "create": lambda client, tmp_path: client.create(),
    "create from snapshot": lambda client, tmp_path: client.create(snapshot_id="snp-1"),
    "create from image": lambda client, tmp_path: client.create(image="python"),
    "snapshots.create": lambda client, tmp_path: client.snapshots.create("sbx-123"),
    "images.import_": lambda client, tmp_path: client.images.import_(
        sandbox_group_id="sbg-abc", name="python", source="python:3.13"
    ),
    "delete_group": lambda client, tmp_path: client.delete_group("sbg-abc"),
    "set_default_group": lambda client, tmp_path: client.set_default_group("sbg-abc"),
    "exec": lambda client, tmp_path: _collect(client.exec("sbx-123", "echo hi")),
    "copy_to": _copy_to_missing_sandbox,
    "copy_from": lambda client, tmp_path: client.copy_from(
        "sbx-123", "/app/hello.txt", tmp_path / "out.txt"
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "call", _SUSPENDED_GROUP_CALLS.values(), ids=list(_SUSPENDED_GROUP_CALLS)
)
async def test_a_suspended_group_raises_sandbox_group_suspended_error(call, tmp_path):
    async def handler(request):
        body = {"code": "sandbox_group_suspended", "message": "group suspended"}
        return httpx2.Response(409, json=body)

    client = _sandbox_client(handler)
    with pytest.raises(SandboxGroupSuspendedError, match="group suspended") as exc:
        await call(client, tmp_path)
    assert isinstance(exc.value, ClientError)
    assert exc.value.code == ErrorCode.SANDBOX_GROUP_SUSPENDED
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_set_default_group_raises_client_error_for_an_unknown_conflict_code():
    async def handler(request):
        return httpx2.Response(409, json={"code": "other", "message": "conflict"})

    client = _sandbox_client(handler)
    with pytest.raises(ClientError) as exc:
        await client.set_default_group("sbg-abc")
    assert type(exc.value) is ClientError


def test_sync_set_default_group_returns_the_default_group():
    captured = []

    def handler(request):
        captured.append(request)
        return httpx2.Response(200, json=SANDBOX_GROUP_JSON)

    client = _sync_sandbox_client(handler)
    assert client.set_default_group("sbg-abc").is_default is True
    assert captured[-1].url.path == "/v1/sandbox-groups/sbg-abc/set-default"


GROUP_ENVIRONMENT_CASES = [
    pytest.param(
        {
            "environment_id": None,
            "group_status": 200,
            "add_status": 201,
            "delete_status": 204,
        },
        "evm-1",
        {
            "requests": [
                {
                    "method": "POST",
                    "path": "/v1/environments/evm-1/resources",
                    "body": {"resourceIds": ["sbg-abc"]},
                },
                {
                    "method": "GET",
                    "path": "/v1/sandbox-groups/sbg-abc",
                    "body": None,
                },
            ],
            "environment_id": "evm-1",
            "error_status": None,
        },
        id="into an environment",
    ),
    pytest.param(
        {
            "environment_id": "evm-1",
            "group_status": 200,
            "add_status": 201,
            "delete_status": 204,
        },
        "evm-2",
        {
            "requests": [
                {
                    "method": "POST",
                    "path": "/v1/environments/evm-2/resources",
                    "body": {"resourceIds": ["sbg-abc"]},
                },
                {
                    "method": "GET",
                    "path": "/v1/sandbox-groups/sbg-abc",
                    "body": None,
                },
            ],
            "environment_id": "evm-2",
            "error_status": None,
        },
        id="to another environment",
    ),
    pytest.param(
        {
            "environment_id": None,
            "group_status": 200,
            "add_status": 404,
            "delete_status": 204,
        },
        "evm-1",
        {
            "requests": [
                {
                    "method": "POST",
                    "path": "/v1/environments/evm-1/resources",
                    "body": {"resourceIds": ["sbg-abc"]},
                },
            ],
            "environment_id": None,
            "error_status": 404,
        },
        id="unknown group or environment",
    ),
    pytest.param(
        {
            "environment_id": None,
            "group_status": 200,
            "add_status": 403,
            "delete_status": 204,
        },
        "evm-1",
        {
            "requests": [
                {
                    "method": "POST",
                    "path": "/v1/environments/evm-1/resources",
                    "body": {"resourceIds": ["sbg-abc"]},
                },
            ],
            "environment_id": None,
            "error_status": 403,
        },
        id="into a protected environment without admin",
    ),
    pytest.param(
        {
            "environment_id": "evm-1",
            "group_status": 200,
            "add_status": 201,
            "delete_status": 204,
        },
        None,
        {
            "requests": [
                {
                    "method": "GET",
                    "path": "/v1/sandbox-groups/sbg-abc",
                    "body": None,
                },
                {
                    "method": "DELETE",
                    "path": "/v1/environments/evm-1/resources?resourceIds=sbg-abc",
                    "body": None,
                },
                {
                    "method": "GET",
                    "path": "/v1/sandbox-groups/sbg-abc",
                    "body": None,
                },
            ],
            "environment_id": None,
            "error_status": None,
        },
        id="clear",
    ),
    pytest.param(
        {
            "environment_id": None,
            "group_status": 200,
            "add_status": 201,
            "delete_status": 204,
        },
        None,
        {
            "requests": [
                {
                    "method": "GET",
                    "path": "/v1/sandbox-groups/sbg-abc",
                    "body": None,
                },
            ],
            "environment_id": None,
            "error_status": None,
        },
        id="clear when not in an environment",
    ),
    pytest.param(
        {
            "environment_id": None,
            "group_status": 404,
            "add_status": 201,
            "delete_status": 204,
        },
        None,
        {
            "requests": [
                {
                    "method": "GET",
                    "path": "/v1/sandbox-groups/sbg-abc",
                    "body": None,
                },
            ],
            "environment_id": None,
            "error_status": 404,
        },
        id="clear an unknown group",
    ),
    pytest.param(
        {
            "environment_id": "evm-1",
            "group_status": 200,
            "add_status": 201,
            "delete_status": 403,
        },
        None,
        {
            "requests": [
                {
                    "method": "GET",
                    "path": "/v1/sandbox-groups/sbg-abc",
                    "body": None,
                },
                {
                    "method": "DELETE",
                    "path": "/v1/environments/evm-1/resources?resourceIds=sbg-abc",
                    "body": None,
                },
            ],
            "environment_id": None,
            "error_status": 403,
        },
        id="clear from a protected environment without admin",
    ),
]


def _group_environment_handler(stub, requests):
    state = {"environment_id": stub["environment_id"]}

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(
            {
                "method": request.method,
                "path": request.url.raw_path.decode(),
                "body": json.loads(request.content) if request.content else None,
            }
        )

        if request.method == "GET":
            group = {**SANDBOX_GROUP_JSON, "environmentId": state["environment_id"]}
            return httpx2.Response(stub["group_status"], json=group)
        if request.method == "POST" and stub["add_status"] == 201:
            state["environment_id"] = request.url.path.split("/")[3]
            return httpx2.Response(201, json=ENVIRONMENT_JSON)
        if request.method == "DELETE" and stub["delete_status"] == 204:
            state["environment_id"] = None
            return httpx2.Response(204)
        status = (
            stub["add_status"] if request.method == "POST" else stub["delete_status"]
        )
        return httpx2.Response(status, json={"message": "failed"})

    return handler


def _group_environment_outcome(requests, group, error):
    return {
        "requests": requests,
        "environment_id": group.environment_id if group is not None else None,
        "error_status": error.status_code if error is not None else None,
    }


async def _await_capturing_client_error(call):
    try:
        return await call, None
    except ClientError as error:
        return None, error


def _call_capturing_client_error(call):
    try:
        return call(), None
    except ClientError as error:
        return None, error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stub", "environment_id", "expected"), GROUP_ENVIRONMENT_CASES
)
async def test_set_group_environment(stub, environment_id, expected):
    # arrange
    requests = []
    client = _sandbox_client(_group_environment_handler(stub, requests))

    # act
    group, error = await _await_capturing_client_error(
        client.set_group_environment("sbg-abc", environment_id)
    )

    # assert
    assert _group_environment_outcome(requests, group, error) == expected


@pytest.mark.parametrize(
    ("stub", "environment_id", "expected"), GROUP_ENVIRONMENT_CASES
)
def test_sync_set_group_environment(stub, environment_id, expected):
    # arrange
    requests = []
    client = _sync_sandbox_client(_group_environment_handler(stub, requests))

    # act
    group, error = _call_capturing_client_error(
        lambda: client.set_group_environment("sbg-abc", environment_id)
    )

    # assert
    assert _group_environment_outcome(requests, group, error) == expected


@pytest.mark.asyncio
async def test_set_group_environment_rejects_an_empty_environment_id():
    requests = []

    async def handler(request):
        requests.append(request)
        return httpx2.Response(500)

    client = _sandbox_client(handler)

    with pytest.raises(ValueError, match="pass None to clear it"):
        await client.set_group_environment("sbg-abc", "")

    assert requests == []


def test_sync_set_group_environment_rejects_an_empty_environment_id():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(500)

    client = _sync_sandbox_client(handler)

    with pytest.raises(ValueError, match="pass None to clear it"):
        client.set_group_environment("sbg-abc", "")

    assert requests == []


def test_sync_create_in_a_suspended_group_raises_sandbox_group_suspended_error():
    def handler(request):
        body = {"code": "sandbox_group_suspended", "message": "group suspended"}
        return httpx2.Response(409, json=body)

    client = _sync_sandbox_client(handler)
    with pytest.raises(SandboxGroupSuspendedError) as exc:
        client.create()
    assert exc.value.status_code == 409


def _ended_sandbox_handler(status: str):
    async def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and request.url.path.endswith("/token"):
            return httpx2.Response(
                409,
                json={
                    "message": "sandbox is not running",
                    "code": "sandbox_not_running",
                },
            )
        if request.method == "GET" and request.url.path == "/v1/sandboxes/sbx-abc":
            return httpx2.Response(
                200,
                json={
                    **SANDBOX_JSON,
                    "status": status,
                    "terminatedAt": "2026-07-17T00:10:00Z",
                },
            )
        raise AssertionError(f"unexpected request {request.method} {request.url}")

    return handler


@pytest.mark.asyncio
async def test_exec_on_ended_sandbox_raises_sandbox_ended_error():
    client = _sandbox_client(_ended_sandbox_handler("terminated"))

    with pytest.raises(SandboxEndedError) as exc_info:
        async for _ in client.exec("sbx-abc", "ls"):
            pass

    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "sandbox_not_running"
    assert exc_info.value.sandbox_status == "terminated"
    assert "sandbox sbx-abc was terminated at 2026-07-17T00:10:00Z" in str(
        exc_info.value
    )


@pytest.mark.asyncio
async def test_copy_to_on_errored_sandbox_raises_sandbox_ended_error(tmp_path):
    source = tmp_path / "hello.txt"
    source.write_text("hi\n")
    client = _sandbox_client(_ended_sandbox_handler("errored"))

    with pytest.raises(SandboxEndedError) as exc_info:
        await client.copy_to("sbx-abc", source, "/app/hello.txt")

    assert exc_info.value.sandbox_status == "errored"
    assert "sandbox sbx-abc errored at 2026-07-17T00:10:00Z" in str(exc_info.value)


_HEADER_CALLS = {
    "create": lambda client: client.create(),
    "from_id": lambda client: client.from_id("sbx-123"),
    "terminate": lambda client: client.terminate("sbx-123"),
    "snapshots.create": lambda client: client.snapshots.create("sbx-123"),
    "snapshots.from_id": lambda client: client.snapshots.from_id(
        sandbox_group_id="sbg-abc", snapshot_id="snp-1"
    ),
    "images.from_id": lambda client: client.images.from_id(
        sandbox_group_id="sbg-abc", image_id="img-1"
    ),
    "delete_group": lambda client: client.delete_group("sbg-abc"),
    "exec": lambda client: _collect(client.exec("sbx-123", "echo hi")),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("call", _HEADER_CALLS.values(), ids=list(_HEADER_CALLS))
async def test_a_rate_limited_call_carries_the_response_headers(call):
    async def handler(request):
        headers = {
            "render-request-id": "req-1",
            "Retry-After": "7",
            "RateLimit-Limit": "100",
            "RateLimit-Remaining": "0",
            "RateLimit-Reset": "7",
        }
        return httpx2.Response(429, json={"message": "slow down"}, headers=headers)

    client = _sandbox_client(handler)
    with pytest.raises(RateLimitError) as exc:
        await call(client)
    assert exc.value.request_id == "req-1"
    assert exc.value.retry_after == 7
    assert exc.value.rate_limit == RateLimit(limit=100, remaining=0, reset=7)


@pytest.mark.asyncio
@pytest.mark.parametrize("call", _HEADER_CALLS.values(), ids=list(_HEADER_CALLS))
async def test_a_not_found_error_carries_the_request_id(call):
    async def handler(request):
        return httpx2.Response(
            404,
            json={"message": "not found"},
            headers={"render-request-id": "req-2"},
        )

    client = _sandbox_client(handler)
    with pytest.raises(ClientError) as exc:
        await call(client)
    assert exc.value.request_id == "req-2"


@pytest.mark.asyncio
async def test_a_sandbox_proxy_error_carries_the_rndr_id(mocker):
    async def proxy_handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(503, headers={"Rndr-ID": "rndr-1", "Retry-After": "3"})

    client = _sandbox_client(_noop_handler)
    mocker.patch.object(
        client.api, "_mint_run_token", new=mocker.AsyncMock(return_value=CONNECT_JSON)
    )
    _patch_proxy(mocker, proxy_handler)

    with pytest.raises(ServerError) as exc:
        await _collect(client.exec("sbx-123", "echo hi"))
    assert exc.value.request_id == "rndr-1"
    assert exc.value.retry_after == 3


def test_sync_rate_limited_create_carries_the_response_headers():
    def handler(request):
        headers = {"render-request-id": "req-1", "Retry-After": "7"}
        return httpx2.Response(429, json={"message": "slow down"}, headers=headers)

    client = _sync_sandbox_client(handler)
    with pytest.raises(RateLimitError) as exc:
        client.create()
    assert exc.value.request_id == "req-1"
    assert exc.value.retry_after == 7


# An edge proxy, not the API, can send an error with a plain text body.
_TEXT_ERROR_CALLS = {**_HEADER_CALLS, "list": lambda client: client.list()}
_SYNC_TEXT_ERROR_CALLS = {
    "create": lambda client: client.create(),
    "from_id": lambda client: client.from_id("sbx-123"),
    "list": lambda client: client.list(),
}
_TEXT_ERRORS = [(429, RateLimitError), (503, ServerError)]


def _text_error_handler(status_code):
    def handler(request):
        headers = {"render-request-id": "req-1", "Retry-After": "7"}
        return httpx2.Response(status_code, text="upstream says no", headers=headers)

    return handler


@pytest.mark.asyncio
@pytest.mark.parametrize(("status_code", "error_type"), _TEXT_ERRORS)
@pytest.mark.parametrize(
    "call", _TEXT_ERROR_CALLS.values(), ids=list(_TEXT_ERROR_CALLS)
)
async def test_an_error_with_a_text_body_keeps_the_status_and_headers(
    call, status_code, error_type
):
    client = _sandbox_client(_text_error_handler(status_code))
    with pytest.raises(error_type, match="upstream says no") as exc:
        await call(client)
    assert exc.value.status_code == status_code
    assert exc.value.request_id == "req-1"
    assert exc.value.retry_after == 7


@pytest.mark.parametrize(("status_code", "error_type"), _TEXT_ERRORS)
@pytest.mark.parametrize(
    "call", _SYNC_TEXT_ERROR_CALLS.values(), ids=list(_SYNC_TEXT_ERROR_CALLS)
)
def test_sync_error_with_a_text_body_keeps_the_status_and_headers(
    call, status_code, error_type
):
    client = _sync_sandbox_client(_text_error_handler(status_code))
    with pytest.raises(error_type, match="upstream says no") as exc:
        call(client)
    assert exc.value.status_code == status_code
    assert exc.value.request_id == "req-1"
    assert exc.value.retry_after == 7


@pytest.mark.asyncio
async def test_a_not_found_with_a_text_body_is_sandbox_not_found():
    client = _sandbox_client(_text_error_handler(404))
    with pytest.raises(SandboxNotFoundError) as exc:
        await client.from_id("sbx-123")
    assert exc.value.request_id == "req-1"


@pytest.mark.asyncio
async def test_a_success_with_a_text_body_is_a_non_json_error():
    async def handler(request):
        return httpx2.Response(200, text="<html>maintenance</html>")

    client = _sandbox_client(handler)
    with pytest.raises(RenderError, match="non-JSON response"):
        await client.from_id("sbx-123")


@pytest.mark.parametrize("recursive", [False, True])
@pytest.mark.parametrize("sync", [False, True])
def test_rm_literal_paths_and_recursive(tmp_path, monkeypatch, recursive, sync):
    from render.sandbox.client_sync import SyncSandboxClient

    client = (SyncSandboxClient if sync else SandboxClient)(
        AuthenticatedClient(base_url="https://api.render.com", token="test")
    )
    target = tmp_path / "-a 'quoted' $(touch injected); *\nfile"
    target.mkdir()
    (target / "child").write_text("data")
    commands = []

    def run(sandbox_id, command, *, owner_id):
        assert sandbox_id == "sbx-test"
        assert owner_id == "tea-test"
        commands.append(command)
        result = subprocess.run(  # noqa: S602 -- executes only the SDK-generated command in a temp directory
            command, shell=True, cwd=tmp_path, capture_output=True, text=True
        )
        yield SandboxExecOutput(stream="stderr", data=result.stderr)
        yield SandboxExecExit(exit_code=result.returncode)

    async def arun(*args, **kwargs):
        for event in run(*args, **kwargs):
            yield event

    monkeypatch.setattr(client, "exec", run if sync else arun)

    def remove(path, **kwargs):
        result = client.rm("sbx-test", path, owner_id="tea-test", **kwargs)
        if not sync:
            asyncio.run(result)

    file = tmp_path / "-file"
    file.write_text("data")
    remove(file.name)
    assert not file.exists()
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    remove(link.name, recursive=True)
    assert not link.is_symlink()
    assert (target / "child").read_text() == "data"

    if not recursive:
        with pytest.raises(RenderError, match="exit code"):
            remove(target.name)
        assert target.is_dir()
    else:
        remove(target.name, recursive=True)
        assert not target.exists()
    assert not (tmp_path / "injected").exists()
    with pytest.raises(RenderError, match="exit code"):
        remove("missing")
    count = len(commands)
    for path in ("", "bad\0path"):
        with pytest.raises(ValueError):
            remove(path)
    assert len(commands) == count


@pytest.mark.parametrize("sync", [False, True])
def test_file_operations(tmp_path, monkeypatch, sync):
    import shutil
    import sys

    from render.sandbox.client_sync import SyncSandboxClient

    # The sandbox is Linux. On macOS use Homebrew's GNU tools for this test.
    tools = tmp_path / "bin"
    tools.mkdir()
    for tool in ("stat", "find", "mv"):
        executable = shutil.which(("g" if sys.platform == "darwin" else "") + tool)
        if executable is None:
            pytest.skip("GNU stat, find and mv are required")
        (tools / tool).symlink_to(executable)
    client = (SyncSandboxClient if sync else SandboxClient)(
        AuthenticatedClient(base_url="https://api.render.com", token="test")
    )
    commands = []

    def run(sandbox_id, command, *, owner_id):
        assert sandbox_id == "sbx-test"
        assert owner_id == "tea-test"
        commands.append(command)
        result = subprocess.run(  # noqa: S602 -- exercises SDK-generated commands against test files
            command,
            shell=True,
            cwd=tmp_path,
            env={**os.environ, "PATH": str(tools) + os.pathsep + os.environ["PATH"]},
            capture_output=True,
            text=True,
        )
        yield SandboxExecOutput(stream="stdout", data=result.stdout)
        yield SandboxExecOutput(stream="stderr", data=result.stderr)
        yield SandboxExecExit(exit_code=result.returncode)

    async def arun(*args, **kwargs):
        for event in run(*args, **kwargs):
            yield event

    monkeypatch.setattr(client, "exec", run if sync else arun)

    def call(method, *args):
        result = getattr(client, method)("sbx-test", *args, owner_id="tea-test")
        return result if sync else asyncio.run(result)

    with pytest.raises(RenderError, match="exit code"):
        call("stat", "-")
    (tmp_path / "-").write_text("hello")
    dash_info = call("stat", "-")
    assert dash_info.type == "file"
    assert dash_info.size == 5

    folder = tmp_path / "-dir '$(touch injected)'\n雪"
    folder.mkdir()
    file = folder / ".hidden\n雪"
    file.write_text("hello")
    (folder / "nested").mkdir()
    (folder / "broken").symlink_to("missing")
    (tmp_path / "folder-link").symlink_to(folder, target_is_directory=True)
    info = call("stat", str(file))
    assert info.type == "file"
    assert info.size == 5
    assert info.mode & 0o170000 == 0o100000
    assert int(info.modified_at.timestamp()) == int(file.stat().st_mtime)
    assert call("stat", str(folder)).type == "directory"
    assert call("stat", str(folder / "broken")).type == "symlink"
    assert call("stat", "folder-link/").type == "symlink"
    expected = {".hidden\n雪", "nested", "broken"}
    assert set(call("listdir", folder.name)) == expected
    assert set(call("listdir", "folder-link")) == expected
    assert call("listdir", str(folder / "nested")) == []
    destination = tmp_path / "-renamed '$(touch injected)'\n雪"
    destination.write_text("old")
    call("rename", str(file), destination.name)
    assert not file.exists()
    assert destination.read_text() == "hello"
    with pytest.raises(RenderError, match="exit code"):
        call("rename", destination.name, str(folder))
    assert destination.is_file()
    for method, args in [
        ("stat", ["missing"]),
        ("listdir", [destination.name]),
        ("listdir", ["missing"]),
        ("rename", ["missing", "new"]),
    ]:
        with pytest.raises(RenderError, match="exit code"):
            call(method, *args)
    count = len(commands)
    for method, args in [
        ("stat", [""]),
        ("stat", ["bad\0path"]),
        ("listdir", [""]),
        ("listdir", ["bad\0path"]),
        ("rename", ["", "new"]),
        ("rename", ["old", "bad\0path"]),
    ]:
        with pytest.raises(ValueError):
            call(method, *args)
    assert len(commands) == count
    assert not (tmp_path / "injected").exists()
