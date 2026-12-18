import base64
import json
import uuid
from datetime import datetime

import pytest

from render import _startup
from render.client.errors import RenderError, ResponseParseError
from render.workflows._models.step import (
    SignalRequest,
    SleepRequest,
    StepKey,
    StepStartRequest,
)
from render.workflows._models.step import StepError as WireStepError
from render.workflows._models.subtask import RunSubtaskRequest, RunSubtaskResponse
from render.workflows._models.wait import FinishedStep, WaitResult
from render.workflows.client import (
    CallbackRequest,
    Status,
    TaskResultResponse,
    UDSClient,
)
from render.workflows.tests.test_flow import encode_zstd


def _new_client(monkeypatch, tmp_path) -> tuple[UDSClient, list[RunSubtaskRequest]]:
    """Build a UDSClient whose subtask calls are stubbed out.

    Returns the client and the list of requests it submits, in call order.
    """
    client = UDSClient(str(tmp_path / "test.sock"))
    captured: list[RunSubtaskRequest] = []

    async def fake_start_subtask(request: RunSubtaskRequest) -> RunSubtaskResponse:
        captured.append(request)
        return RunSubtaskResponse(task_run_id="trn-1")

    async def fake_get_task_result(task_run_id: str) -> TaskResultResponse:
        return TaskResultResponse(status=Status.SUCCESS, result=["ok"])

    monkeypatch.setattr(client, "_start_subtask", fake_start_subtask)
    monkeypatch.setattr(client, "get_task_result", fake_get_task_result)

    return client, captured


@pytest.mark.asyncio
async def test_run_subtask_sets_idempotency_key_and_created_at(monkeypatch, tmp_path):
    client, captured = _new_client(monkeypatch, tmp_path)

    result = await client.run_subtask("my-task", ["arg"])
    assert result == "ok"

    request = captured[0]
    assert isinstance(request.idempotency_key, str)
    # The key must be a well-formed UUID v4.
    assert uuid.UUID(request.idempotency_key).version == 4
    assert isinstance(request.created_at, str)
    # created_at must be a valid ISO-8601 / RFC 3339 timestamp.
    datetime.fromisoformat(request.created_at)


@pytest.mark.asyncio
async def test_run_subtask_generates_a_distinct_key_per_call(monkeypatch, tmp_path):
    client, captured = _new_client(monkeypatch, tmp_path)

    await client.run_subtask("my-task", ["arg"])
    await client.run_subtask("my-task", ["arg"])

    keys = [request.idempotency_key for request in captured]
    assert len(keys) == 2
    assert all(uuid.UUID(key).version == 4 for key in keys)
    assert keys[0] != keys[1]


@pytest.mark.parametrize(
    ("started", "finished", "sdk_started", "query"),
    [
        (1, 2, 3, "?sdk_import_started_at=1&sdk_import_finished_at=2&sdk_started_at=3"),
        (None, None, 3, "?sdk_started_at=3"),
        (None, None, None, ""),
    ],
)
@pytest.mark.asyncio
async def test_get_input_sends_captured_startup_timestamps(
    monkeypatch, tmp_path, started, finished, sdk_started, query
):
    monkeypatch.setattr(_startup, "_import_started_ns", started)
    monkeypatch.setattr(_startup, "_import_finished_ns", finished)
    monkeypatch.setattr(_startup, "_sdk_started_ns", sdk_started)
    client = UDSClient(str(tmp_path / "test.sock"))
    paths: list[str] = []

    async def fake_request(method, path, body):
        paths.append(path)
        return {"task_name": "t", "input": ""}

    monkeypatch.setattr(client, "_request", fake_request)

    await client.get_input()

    assert paths == ["/input" + query]


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"channel_name": "sleep:3"},
        {"action": "proceed"},
        {"action": "suspending"},
    ],
    ids=["empty", "empty-object", "channel", "proceed", "suspending"],
)
def test_step_sleep_posts_the_sleep_and_ignores_the_answer(mocker, tmp_path, body):
    request = mocker.patch(
        "render.workflows.client.request_json_sync", return_value=body
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    assert (
        client.step_sleep(SleepRequest(step_key=StepKey(seq=3), duration_ms=5000))
        is None
    )
    assert request.call_args.kwargs["path"] == "/step-sleep"
    assert request.call_args.kwargs["body"] == {
        "step_key": {"seq": 3, "sub_key": ""},
        "duration_ms": 5000,
    }


def test_step_signal_posts_the_channel_and_ignores_the_answer(mocker, tmp_path):
    request = mocker.patch(
        "render.workflows.client.request_json_sync", return_value=None
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    assert (
        client.step_signal(
            SignalRequest(step_key=StepKey(seq=3), signal_channel="approval")
        )
        is None
    )
    assert request.call_args.kwargs["path"] == "/step-signal"
    assert request.call_args.kwargs["body"] == {
        "step_key": {"seq": 3, "sub_key": ""},
        "signal_channel": "approval",
    }


def test_a_non_json_step_sleep_answer_is_unexpected(mocker, tmp_path):
    request = mocker.patch(
        "render.workflows.client.request_json_sync",
        side_effect=json.JSONDecodeError("expecting value", "doc", 0),
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    with pytest.raises(ResponseParseError, match="sleep failed to parse response"):
        client.step_sleep(SleepRequest(step_key=StepKey(seq=0), duration_ms=5000))
    assert request.call_count == 1


def test_a_hung_step_sleep_is_retried_as_a_timeout(mocker, tmp_path):
    mocker.patch("render.workflows.client.time.sleep")
    request = mocker.patch(
        "render.workflows.client.request_json_sync",
        side_effect=[TimeoutError("timed out"), None],
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    client.step_sleep(SleepRequest(step_key=StepKey(seq=0), duration_ms=5000))

    assert request.call_count == 2


def b64_json(value):
    return base64.b64encode(json.dumps(value).encode()).decode()


@pytest.mark.parametrize("compressed", [False, True])
def test_wait_sends_step_keys_and_decodes_results_by_step_key(
    mocker, tmp_path, compressed
):
    output = {"output": b64_json(["ok"])}
    if compressed:
        output = {
            "output": encode_zstd(b'["ok"]'),
            "output_serializer": 2,
        }
    request = mocker.patch(
        "render.workflows.client.request_json_sync",
        return_value={
            "action": "proceed",
            # Out of request order.
            "results": [
                {
                    "step_key": {"seq": 4},
                    "resolved": True,
                    "result": {"error": {"name": "TaskError", "message": "boom"}},
                },
                {"step_key": {"seq": 1}, "resolved": False},
                {
                    "step_key": {"seq": 2},
                    "resolved": True,
                    "result": output,
                },
            ],
        },
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    result = client.wait([StepKey(seq=1), StepKey(seq=2), StepKey(seq=4)], batch=3)

    assert request.call_args.kwargs["path"] == "/wait"
    assert request.call_args.kwargs["body"] == {
        "targets": [
            {"step_key": {"seq": 1, "sub_key": ""}},
            {"step_key": {"seq": 2, "sub_key": ""}},
            {"step_key": {"seq": 4, "sub_key": ""}},
        ],
        "completion_batch": 3,
    }
    assert request.call_args.kwargs["timeout"] == 60.0
    assert result == WaitResult(
        action="proceed",
        finished=(
            FinishedStep(step_key=StepKey(seq=2), output='["ok"]'),
            FinishedStep(
                step_key=StepKey(seq=4),
                error=WireStepError(name="TaskError", message="boom"),
            ),
        ),
    )


@pytest.mark.parametrize(
    ("serializer", "message"),
    [(2, "invalid json_zstd step payload"), (3, "unsupported step payload serializer")],
)
def test_wait_rejects_invalid_payloads(mocker, tmp_path, serializer, message):
    mocker.patch(
        "render.workflows.client.request_json_sync",
        return_value={
            "action": "proceed",
            "results": [
                {
                    "step_key": {"seq": 0},
                    "resolved": True,
                    "result": {
                        "output": b64_json(["ok"]),
                        "output_serializer": serializer,
                    },
                },
            ],
        },
    )

    client = UDSClient(str(tmp_path / "test.sock"))
    with pytest.raises(ResponseParseError, match=message):
        client.wait([StepKey(seq=0)], batch=1)


def test_a_suspending_wait_carries_no_results(mocker, tmp_path):
    mocker.patch(
        "render.workflows.client.request_json_sync",
        return_value={
            "action": "suspending",
            "results": [{"step_key": {"seq": 0}, "resolved": False}],
        },
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    assert client.wait([StepKey(seq=0)], batch=1) == WaitResult(action="suspending")


@pytest.mark.parametrize(
    "body",
    [
        {"action": "done", "results": []},
        {"action": "proceed", "results": []},
        {"action": "proceed", "results": [{"step_key": {"seq": 0}, "resolved": False}]},
        {"action": "proceed", "results": [{"step_key": {"seq": 7}, "resolved": True}]},
        {
            "action": "proceed",
            "results": [{"step_key": {"seq": 0}, "resolved": True, "result": "x"}],
        },
    ],
    ids=[
        "unknown-action",
        "missing-results",
        "none-resolved",
        "other-step",
        "result-not-object",
    ],
)
def test_wait_rejects_an_answer_that_breaks_the_contract(mocker, tmp_path, body):
    request = mocker.patch(
        "render.workflows.client.request_json_sync", return_value=body
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    with pytest.raises(ResponseParseError, match="wait failed to parse response"):
        client.wait([StepKey(seq=0)], batch=1)
    assert request.call_count == 1


RESOLVED_0 = {"step_key": {"seq": 0}, "resolved": True, "result": {}}


@pytest.mark.parametrize(
    "results",
    [
        [RESOLVED_0],
        [RESOLVED_0, {"step_key": {"seq": 1}, "resolved": False}, RESOLVED_0],
        [
            RESOLVED_0,
            {"step_key": {"seq": 1}, "resolved": False},
            {"step_key": {"seq": 2}, "resolved": False},
        ],
    ],
    ids=["missing", "duplicate", "extra"],
)
def test_wait_rejects_results_that_dont_match_the_targets(mocker, tmp_path, results):
    mocker.patch(
        "render.workflows.client.request_json_sync",
        return_value={"action": "proceed", "results": results},
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    with pytest.raises(ResponseParseError, match="wait failed to parse response"):
        client.wait([StepKey(seq=0), StepKey(seq=1)], batch=1)


def test_wait_rejects_an_answer_that_is_not_json(mocker, tmp_path):
    request = mocker.patch(
        "render.workflows.client.request_json_sync",
        side_effect=json.JSONDecodeError("Expecting value", "<html>", 0),
    )
    client = UDSClient(str(tmp_path / "test.sock"))

    with pytest.raises(
        ResponseParseError, match="wait failed to parse response: not JSON"
    ):
        client.wait([StepKey(seq=0)], batch=1)
    assert request.call_count == 1


@pytest.mark.parametrize(
    "answer",
    [
        [],
        {},
        json.JSONDecodeError("Expecting value", "<html>", 0),
    ],
    ids=["not-an-object", "missing-field", "not-json"],
)
def test_a_step_write_rejects_an_answer_that_breaks_the_contract(
    mocker, tmp_path, answer
):
    request = mocker.patch("render.workflows.client.request_json_sync")
    if isinstance(answer, Exception):
        request.side_effect = answer
    else:
        request.return_value = answer
    client = UDSClient(str(tmp_path / "test.sock"))

    with pytest.raises(
        ResponseParseError, match="record step failed to parse response"
    ):
        client.step_start(StepStartRequest(step_key=StepKey(seq=0), task_name="a"))
    assert request.call_count == 1


@pytest.mark.parametrize(
    "value",
    ["x", ["only"], [[1, 2]], [], [1, 2], {"a": [1]}, None],
)
@pytest.mark.asyncio
async def test_a_subtask_result_reads_back_as_the_task_returned_it(
    monkeypatch, tmp_path, value
):
    client = UDSClient(str(tmp_path / "test.sock"))
    sent: list[dict] = []

    async def fake_request(method, path, body):
        if path == "/callback":
            sent.append(body)
            return None
        if path == "/run-subtask":
            return {"task_run_id": "trn-1"}
        return {"still_running": False, "complete": sent[0]["complete"]}

    monkeypatch.setattr(client, "_request", fake_request)

    await client.post_callback(CallbackRequest(status=Status.SUCCESS, result=value))
    output = json.loads(base64.b64decode(sent[0]["complete"]["output"]))

    assert output == [value]
    assert await client.run_subtask("my-task", []) == value


@pytest.mark.parametrize("output", [[], ["a", "b"], "a"])
@pytest.mark.asyncio
async def test_a_subtask_result_not_in_a_one_item_list_is_an_error(
    monkeypatch, tmp_path, output
):
    client = UDSClient(str(tmp_path / "test.sock"))

    async def fake_start_subtask(request):
        return RunSubtaskResponse(task_run_id="trn-1")

    async def fake_get_task_result(task_run_id):
        return TaskResultResponse(status=Status.SUCCESS, result=output)

    monkeypatch.setattr(client, "_start_subtask", fake_start_subtask)
    monkeypatch.setattr(client, "get_task_result", fake_get_task_result)

    with pytest.raises(RenderError, match="unexpected task result"):
        await client.run_subtask("my-task", [])
