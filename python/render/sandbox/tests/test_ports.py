import inspect
import json

import httpx2
import pytest

from render.public_api.client import AuthenticatedClient
from render.sandbox.client import SandboxClient
from render.sandbox.client_sync import SyncSandboxClient
from render.sandbox.errors import PortLimitExceededError, PortNotExposedError
from render.sandbox.types import ExposedPort

SANDBOX_JSON = {
    "id": "sbx-abc",
    "status": "creating",
    "plan": "1c-2g",
    "networkPolicy": {"type": "allow-all"},
    "region": "oregon",
    "timeoutSeconds": 300,
    "idleTimeoutSeconds": 900,
    "createdAt": "2026-09-01T00:00:00Z",
    "terminatedAt": None,
}

EXPOSED_PORT_RESPONSE = {
    "protocol": "tcp",
    "port": 8080,
    "url": "https://sbx-abc--8080.onrender.run",
}

EXPOSED_PORT = ExposedPort(
    protocol="tcp",
    port=8080,
    url="https://sbx-abc--8080.onrender.run",
)


def _client_factory(client_type):
    def make(handler, *, default_owner_id="tea-test"):
        internal = AuthenticatedClient(
            base_url="https://api.test/v1",
            token="test-token",
            httpx_args={"transport": httpx2.MockTransport(handler)},
        )
        return client_type(internal, default_owner_id=default_owner_id)

    return make


@pytest.fixture(params=[SandboxClient, SyncSandboxClient], ids=["async", "sync"])
def make_client(request):
    return _client_factory(request.param)


async def _resolve(value):
    return await value if inspect.isawaitable(value) else value


REQUEST_CASES = [
    pytest.param(
        "PUT",
        200,
        EXPOSED_PORT_RESPONSE,
        lambda client: client.ports.expose("sbx-abc", 8080),
        "/v1/sandboxes/sbx-abc/ports/8080",
        EXPOSED_PORT,
        id="expose",
    ),
    pytest.param(
        "DELETE",
        204,
        None,
        lambda client: client.ports.hide("sbx-abc", 8080),
        "/v1/sandboxes/sbx-abc/ports/8080",
        None,
        id="hide",
    ),
    pytest.param(
        "GET",
        200,
        EXPOSED_PORT_RESPONSE,
        lambda client: client.ports.get("sbx-abc", 8080),
        "/v1/sandboxes/sbx-abc/ports/8080",
        EXPOSED_PORT,
        id="get",
    ),
    pytest.param(
        "GET",
        200,
        [EXPOSED_PORT_RESPONSE],
        lambda client: client.ports.list("sbx-abc"),
        "/v1/sandboxes/sbx-abc/ports",
        [EXPOSED_PORT],
        id="list",
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "status", "response_json", "call", "path", "expected"),
    REQUEST_CASES,
)
async def test_sends_the_default_owner_id_and_returns_the_result(
    make_client, method, status, response_json, call, path, expected
):
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["request"] = (
            request.method,
            request.url.path,
            dict(request.url.params),
        )
        if response_json is None:
            return httpx2.Response(status)
        return httpx2.Response(status, json=response_json)

    client = make_client(handler)
    result = await _resolve(call(client))

    assert captured["request"] == (method, path, {"ownerId": "tea-test"})
    assert result == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "status", "response_json", "call", "path", "expected"),
    REQUEST_CASES,
)
async def test_omits_the_owner_id_when_none_is_configured(
    make_client, method, status, response_json, call, path, expected
):
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["query"] = dict(request.url.params)
        if response_json is None:
            return httpx2.Response(status)
        return httpx2.Response(status, json=response_json)

    client = make_client(handler, default_owner_id=None)
    await _resolve(call(client))

    assert captured["query"] == {}


@pytest.mark.asyncio
async def test_a_caller_owner_id_overrides_the_default(make_client):
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["query"] = dict(request.url.params)
        return httpx2.Response(200, json=EXPOSED_PORT_RESPONSE)

    client = make_client(handler)
    await _resolve(client.ports.expose("sbx-abc", 8080, owner_id="tea-other"))

    assert captured["query"] == {"ownerId": "tea-other"}


@pytest.mark.asyncio
async def test_create_sends_expose_ports_as_tcp_and_returns_their_urls(make_client):
    captured = {}
    exposed_ports_response = [
        EXPOSED_PORT_RESPONSE,
        {
            "protocol": "tcp",
            "port": 6080,
            "url": "https://sbx-abc--6080.onrender.run",
        },
    ]

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(
            201, json={**SANDBOX_JSON, "exposed_ports": exposed_ports_response}
        )

    client = make_client(handler)
    sandbox = await _resolve(client.create(expose_ports=[8080, 6080]))

    assert captured["body"]["exposed_ports"] == [
        {"protocol": "tcp", "port": 8080},
        {"protocol": "tcp", "port": 6080},
    ]
    assert sandbox.exposed_ports == [
        EXPOSED_PORT,
        ExposedPort(
            protocol="tcp",
            port=6080,
            url="https://sbx-abc--6080.onrender.run",
        ),
    ]


@pytest.mark.asyncio
async def test_a_sandbox_without_exposed_ports_has_an_empty_list(make_client):
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(201, json=SANDBOX_JSON)

    client = make_client(handler)
    sandbox = await _resolve(client.create())

    assert sandbox.exposed_ports == []


@pytest.mark.asyncio
async def test_expose_raises_port_limit_exceeded_with_the_limit_and_usage(
    make_client,
):
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            409,
            json={
                "code": "port_limit_exceeded",
                "message": "too many ports",
                "limit": 10,
                "usage": 10,
            },
        )

    client = make_client(handler)
    with pytest.raises(PortLimitExceededError) as excinfo:
        await _resolve(client.ports.expose("sbx-abc", 9000))

    error = excinfo.value
    assert (
        str(error),
        error.code,
        error.status_code,
        error.limit,
        error.usage,
    ) == ("expose port 9000 failed: too many ports", "port_limit_exceeded", 409, 10, 10)


@pytest.mark.asyncio
async def test_get_raises_port_not_exposed(make_client):
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            404,
            json={"code": "port_not_exposed", "message": "port 8080 is not exposed"},
        )

    client = make_client(handler)
    with pytest.raises(PortNotExposedError) as excinfo:
        await _resolve(client.ports.get("sbx-abc", 8080))

    error = excinfo.value
    assert (str(error), error.code, error.status_code) == (
        "retrieve port 8080 failed: port 8080 is not exposed",
        "port_not_exposed",
        404,
    )
