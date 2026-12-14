import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http import HTTPStatus

import httpx2
import pytest

from render.client.errors import (
    ClientError,
    RateLimit,
    RateLimitError,
    RenderError,
    ServerError,
    TimeoutError,
)
from render.client.util import (
    _handle_wrapper_exception,
    handle_api_error,
    handle_http_error,
    handle_httpx_exception,
    handle_storage_http_error,
    request_errors,
    retry_with_backoff,
)
from render.public_api.models.error import Error
from render.public_api.types import UNSET, Response


class TestException(Exception):
    pass


@pytest.mark.asyncio
async def test_retry_with_backoff_success():
    async def fn() -> int:
        return 1

    result = await retry_with_backoff(fn)
    assert result == 1


@pytest.mark.asyncio
async def test_retry_with_backoff_failure():
    async def fn() -> int:
        raise TestException("Test failure")

    with pytest.raises(TestException):
        result = await retry_with_backoff(
            fn, max_retries=2, poll_interval=0.001, backoff_factor=1.0
        )
        assert result is None


@pytest.mark.asyncio
async def test_retry_with_backoff_success_after_failure():
    count = 0

    async def fn() -> int:
        nonlocal count
        count += 1
        if count == 1:
            raise TestException("Test failure")
        else:
            return 1

    result = await retry_with_backoff(
        fn, max_retries=2, poll_interval=0.001, backoff_factor=1.0
    )
    assert result == 1


@pytest.mark.asyncio
async def test_retry_with_backoff_success_after_failure_with_exempted_exception():
    count = 0

    async def fn() -> int:
        nonlocal count
        count += 1
        raise TestException("Test failure")

    with pytest.raises(TestException):
        result = await retry_with_backoff(
            fn,
            max_retries=2,
            poll_interval=0.001,
            backoff_factor=1.0,
            exempted_exceptions=(TestException,),
        )
        assert result is None
        assert count == 1


def test_handle_http_error_4xx():
    response = httpx2.Response(
        status_code=404, json={"message": "Not found"}, text="Not found"
    )
    with pytest.raises(
        ClientError, match="API request failed with status 404: Not found"
    ):
        handle_http_error(response, "API request")


@pytest.mark.parametrize("status_code", [404, 408, 429])
def test_error_handlers_set_the_status_code_on_client_errors(status_code):
    httpx_response = httpx2.Response(status_code=status_code, text="error")
    api_response = Response(
        status_code=status_code,
        content=b"",
        headers={},
        parsed=Error(message="error"),
    )

    for raise_error in (
        lambda: handle_http_error(httpx_response, "API request"),
        lambda: handle_storage_http_error(httpx_response, "upload"),
        lambda: handle_api_error(api_response, "API request"),
    ):
        with pytest.raises(ClientError) as excinfo:
            raise_error()
        assert excinfo.value.status_code == status_code


@pytest.mark.parametrize("status_code", [500, 503])
def test_error_handlers_set_the_status_code_on_server_errors(status_code):
    httpx_response = httpx2.Response(status_code=status_code, text="error")
    api_response = Response(
        status_code=status_code, content=b"error", headers={}, parsed=None
    )

    for raise_error in (
        lambda: handle_http_error(httpx_response, "API request"),
        lambda: handle_storage_http_error(httpx_response, "upload"),
        lambda: handle_api_error(api_response, "API request"),
    ):
        with pytest.raises(ServerError) as excinfo:
            raise_error()
        assert excinfo.value.status_code == status_code


def test_handle_http_error_5xx():
    response = httpx2.Response(
        status_code=500,
        json={"error": "Internal server error"},
        text="Internal server error",
    )
    with pytest.raises(
        ServerError, match="API request failed with status 500: Internal server error"
    ):
        handle_http_error(response, "API request")


def test_handle_httpx_exception_timeout():
    exception = httpx2.TimeoutException("Request timed out")
    with pytest.raises(TimeoutError, match="HTTP request timed out"):
        handle_httpx_exception(exception, "HTTP request")


def test_handle_httpx_exception_remote_protocol_error():
    exception = httpx2.RemoteProtocolError(
        "Server disconnected without sending a response."
    )
    with pytest.raises(ServerError, match="failed due to network error"):
        handle_httpx_exception(exception, "get task result")


def test_handle_api_error_client_error():
    response = Response(
        status_code=400, content=b"", headers={}, parsed=Error(message="Bad request")
    )
    with pytest.raises(ClientError, match="API request failed: Bad request"):
        handle_api_error(response, "API request")


def test_handle_api_error_server_error():
    response = Response(
        status_code=500,
        content=b"",
        headers={},
        parsed=Error(message="Internal server error"),
    )
    with pytest.raises(ServerError, match="API request failed: Internal server error"):
        handle_api_error(response, "API request")


def test_handle_api_error_with_unset_message():
    """When Error has Unset message, should fallback to 'Unknown error occurred'."""
    response = Response(
        status_code=400,
        content=b"",
        headers={},
        parsed=Error(message=UNSET),
    )
    with pytest.raises(ClientError, match="API request failed: Unknown error occurred"):
        handle_api_error(response, "API request")


def test_handle_api_error_extracts_message_from_content_when_parsed_is_none():
    """When parsed is None, should extract error message from response content."""
    response = Response(
        status_code=400,
        content=b'{"message": "limit must be a positive integer"}',
        headers={},
        parsed=None,
    )
    with pytest.raises(ClientError, match="limit must be a positive integer"):
        handle_api_error(response, "API request")


def test_handle_api_error_sets_code_from_parsed_error():
    response = Response(
        status_code=409,
        content=b"",
        headers={},
        parsed=Error(message="sandbox is suspended", code="sandbox_not_running"),
    )
    with pytest.raises(ClientError, match="sandbox is suspended") as excinfo:
        handle_api_error(response, "create snapshot")
    assert excinfo.value.code == "sandbox_not_running"


def test_handle_api_error_sets_code_from_content_when_parsed_is_none():
    response = Response(
        status_code=409,
        content=b'{"message": "still creating", "code": "snapshot_creating"}',
        headers={},
        parsed=None,
    )
    with pytest.raises(ClientError) as excinfo:
        handle_api_error(response, "delete snapshot")
    assert excinfo.value.code == "snapshot_creating"


def test_handle_api_error_code_is_none_when_absent():
    response = Response(
        status_code=400, content=b"", headers={}, parsed=Error(message="Bad request")
    )
    with pytest.raises(ClientError) as excinfo:
        handle_api_error(response, "API request")
    assert excinfo.value.code is None


def test_handle_api_error_ignores_non_string_code_in_content():
    response = Response(
        status_code=409,
        content=b'{"message": "still creating", "code": 409}',
        headers={},
        parsed=None,
    )
    with pytest.raises(ClientError) as excinfo:
        handle_api_error(response, "delete snapshot")
    assert excinfo.value.code is None


def test_handle_api_error_uses_a_text_body_as_the_message():
    response = Response(
        status_code=400,
        content=b"Not a JSON response\n",
        headers={},
        parsed=None,
    )
    with pytest.raises(ClientError, match="API request failed: Not a JSON response$"):
        handle_api_error(response, "API request")


def test_handle_wrapper_exception_reraises_render_error():
    with pytest.raises(RenderError, match="already a render error"):
        _handle_wrapper_exception(RenderError("already a render error"), "op")


def test_handle_wrapper_exception_httpx_request_error():
    exc = httpx2.TimeoutException("timed out")
    with pytest.raises(TimeoutError, match="op timed out"):
        _handle_wrapper_exception(exc, "op")


def test_handle_wrapper_exception_json_decode_error():
    exc = json.JSONDecodeError("Expecting value", "Unauthorized\n", 0)
    with pytest.raises(
        RenderError, match="server returned a non-JSON response: Unauthorized"
    ):
        _handle_wrapper_exception(exc, "create task")


def test_handle_wrapper_exception_json_decode_error_empty_body():
    exc = json.JSONDecodeError("Expecting value", "", 0)
    with pytest.raises(
        RenderError, match="server returned a non-JSON response: empty response"
    ):
        _handle_wrapper_exception(exc, "create task")


def test_handle_wrapper_exception_unexpected_error():
    exc = ValueError("something weird")
    with pytest.raises(
        RenderError, match="failed with unexpected error: something weird"
    ):
        _handle_wrapper_exception(exc, "op")


def test_request_errors_passes_through_when_nothing_is_raised():
    with request_errors("op"):
        pass


def test_request_errors_reraises_render_error():
    with (
        pytest.raises(ClientError, match="already a render error"),
        request_errors("op"),
    ):
        raise ClientError("already a render error")


def test_request_errors_translates_httpx_request_error():
    with pytest.raises(TimeoutError, match="op timed out"), request_errors("op"):
        raise httpx2.TimeoutException("timed out")


def test_request_errors_wraps_unexpected_error():
    with (
        pytest.raises(RenderError, match="failed with unexpected error: boom"),
        request_errors("op"),
    ):
        raise ValueError("boom")


class TestHandleStorageHttpError:
    """Tests for handle_storage_http_error function."""

    def test_404_with_s3_xml_error_does_not_expose_raw_content(self):
        """Verify that raw S3 XML error content is not exposed in error message."""
        s3_xml_error = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Error><Code>NoSuchKey</Code>"
            "<Message>The specified key does not exist.</Message>"
            "<Key>tea-d3tc3fuuk2gs73d0paug/foo/bar/test.txt</Key>"
            "<RequestId>95N55HR7H0QBF3X9</RequestId>"
            "<HostId>QfLXA55SGkqZ6VEKV97lgMjiFNWRFhpTj29FAylq2SOh2LJFMyvHuRdUjDu1IaZ"
            "/NmQR0znt4/0=</HostId></Error>"
        )

        response = httpx2.Response(status_code=404, text=s3_xml_error)

        with pytest.raises(ClientError) as exc_info:
            handle_storage_http_error(response, "download object")

        error_message = str(exc_info.value)

        # Should contain sanitized message
        assert "failed with status 404" in error_message
        assert "object not found" in error_message

        # Should NOT contain sensitive/raw content
        assert "NoSuchKey" not in error_message
        assert "tea-d3tc3fuuk2gs73d0paug" not in error_message
        assert "RequestId" not in error_message
        assert "HostId" not in error_message

    def test_403_access_denied_does_not_expose_bucket_info(self):
        """Verify that storage bucket info is not exposed in error message."""
        gcs_error = (
            "<?xml version='1.0' encoding='UTF-8'?>"
            "<Error><Code>AccessDenied</Code><Message>Access denied.</Message>"
            "<Details>render-objects-bucket/some/path</Details></Error>"
        )

        response = httpx2.Response(status_code=403, text=gcs_error)

        with pytest.raises(ClientError) as exc_info:
            handle_storage_http_error(response, "upload object")

        error_message = str(exc_info.value)

        # Should contain sanitized message
        assert "failed with status 403" in error_message
        assert "access denied" in error_message

        # Should NOT contain sensitive info
        assert "render-objects-bucket" not in error_message
        assert "AccessDenied" not in error_message

    def test_500_server_error(self):
        """Verify 5xx errors raise ServerError with sanitized message."""
        response = httpx2.Response(
            status_code=500,
            text="Internal Server Error: connection to storage backend failed",
        )

        with pytest.raises(ServerError) as exc_info:
            handle_storage_http_error(response, "download object")

        error_message = str(exc_info.value)

        # Should contain sanitized message
        assert "failed with status 500" in error_message
        assert "storage service temporarily unavailable" in error_message

        # Should NOT contain raw error content
        assert "Internal Server Error" not in error_message
        assert "storage backend" not in error_message

    def test_413_payload_too_large(self):
        """Verify 413 errors are handled with appropriate message."""
        xml_error = '<?xml version="1.0"?><Error><Code>EntityTooLarge</Code><MaxSizeAllowed>5368709120</MaxSizeAllowed></Error>'
        response = httpx2.Response(status_code=413, text=xml_error)

        with pytest.raises(ClientError) as exc_info:
            handle_storage_http_error(response, "upload object")

        error_message = str(exc_info.value)

        assert "failed with status 413" in error_message
        assert "object too large" in error_message
        assert "EntityTooLarge" not in error_message
        assert "MaxSizeAllowed" not in error_message

    def test_success_response_does_not_raise(self):
        """Verify successful responses don't raise exceptions."""
        response = httpx2.Response(status_code=200, text="OK")
        # Should not raise
        handle_storage_http_error(response, "download object")


_RATE_LIMITED_HEADERS = {
    "render-request-id": "req-1",
    "Retry-After": "7",
    "RateLimit-Limit": "100",
    "RateLimit-Remaining": "0",
    "RateLimit-Reset": "7",
}


def _raise_from_http_error(status_code: int) -> None:
    response = httpx2.Response(status_code, text="error", headers=_RATE_LIMITED_HEADERS)
    handle_http_error(response, "API request")


def _raise_from_api_error(status_code: int) -> None:
    response = Response(
        status_code=HTTPStatus(status_code),
        content=b"",
        headers=httpx2.Headers(_RATE_LIMITED_HEADERS),
        parsed=Error(message="error"),
    )
    handle_api_error(response, "API request")


@pytest.mark.parametrize("raise_error", [_raise_from_http_error, _raise_from_api_error])
@pytest.mark.parametrize(
    ("status_code", "error_type"), [(429, RateLimitError), (503, ServerError)]
)
def test_error_handlers_carry_the_response_headers(
    raise_error, status_code, error_type
):
    with pytest.raises(error_type) as excinfo:
        raise_error(status_code)
    assert excinfo.value.status_code == status_code
    assert excinfo.value.request_id == "req-1"
    assert excinfo.value.retry_after == 7
    assert excinfo.value.rate_limit == RateLimit(limit=100, remaining=0, reset=7)


def test_error_handlers_leave_absent_headers_unset():
    response = httpx2.Response(429, text="error")

    with pytest.raises(RateLimitError) as excinfo:
        handle_http_error(response, "API request")
    assert excinfo.value.request_id is None
    assert excinfo.value.retry_after is None
    assert excinfo.value.rate_limit is None


@pytest.mark.parametrize(
    ("offset", "expected"),
    [(timedelta(seconds=120), (119, 120)), (timedelta(seconds=-60), (0, 0))],
)
def test_error_handlers_convert_a_date_retry_after_to_seconds(offset, expected):
    retry_at = format_datetime(datetime.now(timezone.utc) + offset, usegmt=True)
    response = httpx2.Response(503, text="error", headers={"Retry-After": retry_at})

    with pytest.raises(ServerError) as excinfo:
        handle_http_error(response, "API request")
    assert expected[0] <= excinfo.value.retry_after <= expected[1]


def test_retry_after_unknown_zone_is_utc():
    # "-0000" means no zone (RFC 5322); it parses to a naive datetime.
    retry_at = format_datetime(
        datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=120)
    )
    assert retry_at.endswith("-0000")  # guard: the header really has no zone
    response = httpx2.Response(503, text="error", headers={"Retry-After": retry_at})

    with pytest.raises(ServerError) as excinfo:
        handle_http_error(response, "API request")
    assert 119 <= excinfo.value.retry_after <= 120


def test_error_handlers_read_malformed_rate_limit_headers_as_zero():
    response = httpx2.Response(
        503,
        text="error",
        headers={"RateLimit-Limit": "lots"},
    )

    with pytest.raises(ServerError) as excinfo:
        handle_http_error(response, "API request")
    assert excinfo.value.rate_limit == RateLimit(limit=0, remaining=0, reset=0)
