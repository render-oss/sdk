from __future__ import annotations

import functools
import json
import logging
from collections.abc import Awaitable, Callable, Generator, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Any, NoReturn

import httpx2

from render.client.errors import (
    ClientError,
    RateLimit,
    RateLimitError,
    RenderError,
    ServerError,
    TimeoutError,
)
from render.public_api.types import Response, Unset
from render.retry import retry_with_backoff as retry_with_backoff

if TYPE_CHECKING:
    from render.public_api.models.error import Error

logger = logging.getLogger(__name__)


def error_context(headers: Mapping[str, str]) -> dict[str, Any]:
    """The request ID, Retry-After and rate limit from an error response's
    headers, as keyword arguments for ClientError and ServerError.

    Calls to a sandbox don't pass through the API, so they carry the edge
    proxy's Rndr-ID instead of render-request-id. The API sends the three
    RateLimit-* headers together, so one stands for all."""

    def int_or_zero(value: str | None) -> int:
        # A RateLimit-* header that isn't an integer reads as 0, as in Go.
        try:
            return int(value) if value is not None else 0
        except ValueError:
            return 0

    retry_after = headers.get("Retry-After")
    limit = headers.get("RateLimit-Limit")
    return {
        "request_id": headers.get("render-request-id") or headers.get("Rndr-ID"),
        "retry_after": _retry_after_seconds(retry_after),
        "rate_limit": RateLimit(
            limit=int_or_zero(limit),
            remaining=int_or_zero(headers.get("RateLimit-Remaining")),
            reset=int_or_zero(headers.get("RateLimit-Reset")),
        )
        if limit is not None
        else None,
    }


def _retry_after_seconds(value: str | None) -> int | None:
    """Retry-After is either a number of seconds or an HTTP date to wait until."""
    if value is None:
        return None
    if value.isdigit():
        return int(value)
    try:
        retry_at = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return max(0, int((retry_at - datetime.now(timezone.utc)).total_seconds()))


def handle_http_error(response: httpx2.Response, operation: str) -> None:
    """
    Translate HTTP response errors into appropriate custom exceptions.

    Args:
        response: The HTTPX response object
        operation: Description of the operation that failed (for error messages)

    Raises:
        ClientError: For 4xx client errors
        ServerError: For 5xx server errors
    """
    if response.status_code >= 400:
        try:
            # Try to get error message from JSON response
            error_data = response.json()
            if isinstance(error_data, dict):
                error_message = error_data.get(
                    "message", error_data.get("error", response.text)
                )
            else:
                error_message = response.text
        except Exception:
            # Fallback to raw response text if JSON parsing fails
            error_message = response.text

        base_message = f"{operation} failed with status {response.status_code}"
        full_message = (
            f"{base_message}: {error_message}" if error_message else base_message
        )

        context = error_context(response.headers)
        if response.status_code == 429:
            raise RateLimitError(full_message, status_code=429, **context)
        if 400 <= response.status_code < 500:
            raise ClientError(full_message, status_code=response.status_code, **context)
        elif response.status_code >= 500:
            raise ServerError(full_message, status_code=response.status_code, **context)


def storage_error_message(status_code: int) -> str:
    """
    Get a sanitized error message for storage operations based on HTTP status code.

    This function maps common HTTP status codes to user-friendly error messages
    without exposing implementation details from storage providers.

    Args:
        status_code: The HTTP status code from the storage response

    Returns:
        A sanitized error message suitable for user display
    """
    if status_code == 400:
        return "bad request"
    if status_code in (401, 403):
        return "access denied"
    if status_code == 404:
        return "object not found"
    if status_code == 409:
        return "conflict"
    if status_code == 413:
        return "object too large"
    if status_code == 429:
        return "rate limited, please try again later"
    if status_code in (500, 502, 503, 504):
        return "storage service temporarily unavailable"
    return "unexpected error"


def handle_storage_http_error(response: httpx2.Response, operation: str) -> None:
    """
    Translate HTTP response errors from storage operations into appropriate exceptions.

    Unlike handle_http_error, this function uses sanitized error messages instead of
    raw response content to avoid exposing storage provider implementation details
    (e.g., S3 XML error responses with internal keys and request IDs).

    Args:
        response: The HTTPX response object from a storage operation
        operation: Description of the operation that failed (for error messages)

    Raises:
        ClientError: For 4xx client errors
        ServerError: For 5xx server errors
    """
    if response.status_code >= 400:
        message = storage_error_message(response.status_code)
        full_message = (
            f"{operation} failed with status {response.status_code}: {message}"
        )

        if response.status_code == 429:
            raise RateLimitError(full_message, status_code=429)
        if 400 <= response.status_code < 500:
            raise ClientError(full_message, status_code=response.status_code)
        elif response.status_code >= 500:
            raise ServerError(full_message, status_code=response.status_code)


def handle_httpx_exception(exc: Exception, operation: str = "HTTP request") -> NoReturn:
    """
    Translate HTTPX exceptions into appropriate custom exceptions.

    Args:
        exc: The HTTPX exception
        operation: Description of the operation that failed (for error messages)

    Raises:
        TimeoutError: For timeout-related errors
        ClientError: For other client-side errors
        ServerError: For connection errors that might indicate server issues
    """
    if isinstance(exc, httpx2.TimeoutException):
        raise TimeoutError(f"{operation} timed out: {exc}") from exc
    elif isinstance(
        exc, (httpx2.ConnectError, httpx2.NetworkError, httpx2.RemoteProtocolError)
    ):
        raise ServerError(f"{operation} failed due to network error: {exc}") from exc
    elif isinstance(exc, httpx2.RequestError):
        raise ClientError(f"{operation} failed: {exc}") from exc
    else:
        # Fallback for other exceptions
        raise RenderError(f"{operation} failed with unexpected error: {exc}") from exc


def handle_api_error(
    response: Response[Any | Error], operation: str = "API request"
) -> None:
    """
    Convert an API Error object into the appropriate custom exception.

    Args:
        response: The API Response object that may contain an error
        operation: Description of the operation that failed (for error messages)

    Raises:
        ClientError: For client errors (typically 4xx equivalent)
        ServerError: For server errors (typically 5xx equivalent)
        RenderError: For unknown errors
    """
    # Imported lazily so the workflow worker path stays fast — workers that
    # never hit an API error path should not pull in the public_api models.
    from render.public_api.models.error import Error

    message: str | None = None
    error_id: str | None = None
    code: str | None = None

    # Try to extract error info from parsed response
    if isinstance(response.parsed, Error):
        raw_message = getattr(response.parsed, "message", None)
        if raw_message is not None and not isinstance(raw_message, Unset):
            message = raw_message
        raw_id = getattr(response.parsed, "id", None)
        if raw_id is not None and not isinstance(raw_id, Unset):
            error_id = raw_id
        raw_code = getattr(response.parsed, "code", None)
        if raw_code is not None and not isinstance(raw_code, Unset):
            code = raw_code
    elif response.parsed is None and response.content:
        # Parsed is None for an undocumented status, or for a body that is not
        # the documented JSON. Read the raw content instead.
        try:
            error_data = json.loads(response.content)
        except ValueError:  # JSONDecodeError and UnicodeDecodeError
            error_data = None
        if isinstance(error_data, dict):
            message = error_data.get("message")
            error_id = error_data.get("id")
            raw_code = error_data.get("code")
            code = raw_code if isinstance(raw_code, str) else None
        else:
            # An edge proxy sends plain text or HTML. That text is the message.
            message = response.content.decode(errors="replace").strip()

    # Fallback to generic message if not available
    if not message:
        message = "Unknown error occurred"

    # Build full message with error ID if available
    if error_id:
        full_message = f"{operation} failed: {message} (ID: {error_id})"
    else:
        full_message = f"{operation} failed: {message}"

    if response.status_code:
        context = error_context(response.headers)
        if response.status_code == 429:
            raise RateLimitError(full_message, code=code, status_code=429, **context)
        if response.status_code >= 400 and response.status_code < 500:
            raise ClientError(
                full_message, code=code, status_code=response.status_code, **context
            )
        elif response.status_code >= 500:
            raise ServerError(full_message, status_code=response.status_code, **context)
    else:
        raise ClientError(full_message, code=code)


def _handle_wrapper_exception(exc: Exception, operation: str) -> NoReturn:
    """
    Translate exceptions caught by handle_http_errors into custom exceptions.

    Shared by both the async and sync versions of the decorator.
    """
    if isinstance(exc, RenderError):
        raise exc
    if isinstance(exc, httpx2.RequestError):
        handle_httpx_exception(exc, operation)
    if isinstance(exc, json.JSONDecodeError):
        body = exc.doc.strip() if exc.doc else "empty response"
        raise RenderError(
            f"{operation} failed: server returned a non-JSON response: {body}"
        ) from exc
    raise RenderError(f"{operation} failed with unexpected error: {exc}") from exc


@contextmanager
def request_errors(operation: str) -> Generator[None, None, None]:
    """
    Context manager form of handle_http_errors for a single request.

    Translates HTTPX exceptions and non-JSON responses raised inside the block
    into custom exceptions. Unlike the decorator, it leaves the HTTP status of
    the response to the caller.
    """
    try:
        yield
    except Exception as exc:
        _handle_wrapper_exception(exc, operation)


def handle_http_errors(operation: str):
    """
    Decorator that handles HTTPX exceptions and HTTP error responses.

    This decorator wraps async functions that make HTTP requests and translates
    any HTTPX exceptions or HTTP error responses into appropriate custom exceptions.

    Args:
        operation: Description of the operation for error messages.

    Example:
        @handle_http_errors("create task")
        async def create_task_api_call():
            async with httpx2.AsyncClient() as client:
                response = await client.post("/tasks", json=data)
                return response
    """

    def decorator(func: Callable[..., Awaitable[Response[Any | Error]]]):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            try:
                result = await func(*args, **kwargs)
            except Exception as exc:
                _handle_wrapper_exception(exc, operation)
            handle_api_error(result, operation)
            return result

        return wrapper

    return decorator
