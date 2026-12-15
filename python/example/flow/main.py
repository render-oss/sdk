"""Inline retries for a transient operation, a durable sleep, async steps, and
waiting for a signal."""

import logging
from datetime import timedelta

import httpx2

from render import FlowContext, Retry, Workflows

logger = logging.getLogger(__name__)
app = Workflows()


@app.flow
async def inline_retry(ctx: FlowContext) -> int:
    """Return 3 after two local retries within one flow attempt."""
    attempts = 0

    def fail_twice() -> int:
        """Stand in for an operation that has two transient failures."""
        nonlocal attempts
        attempts += 1
        logger.info("Inline step attempt %s", attempts)
        if attempts < 3:
            raise ValueError("Example transient failure")
        return attempts

    # Inline step: retries in this process and returns its recorded result on replay.
    return await ctx.step(
        "transient_operation",
        fail_twice,
        retry=Retry(max_retries=2, wait_duration_ms=100, backoff_scaling=2),
    )


@app.flow
async def remind_to_finish_signup(ctx: FlowContext, email: str) -> str:
    """Welcome a new user, then remind them twice to finish signing up."""
    welcome = await ctx.step("send_welcome", send_email, email, "welcome")
    # The flow can stop at the sleep and wake a day later in a new attempt.
    # That attempt reruns the flow from the top, and the welcome step returns
    # its recorded result instead of emailing again, so this logs the same
    # value after every wake.
    logger.info("Sent %s", welcome)
    await ctx.sleep("1d")
    await ctx.step("send_reminder", send_email, email, "reminder")
    await ctx.sleep(timedelta(days=6))
    return await ctx.step("send_last_reminder", send_email, email, "last_reminder")


def send_email(email: str, template: str) -> str:
    """Stand in for an email provider."""
    logger.info("Sending %s to %s", template, email)
    return f"{template}:{email}"


_status_api: httpx2.AsyncClient | None = None
_status_transport: httpx2.AsyncBaseTransport | None = None


def use_status_transport(transport: httpx2.AsyncBaseTransport | None) -> None:
    global _status_api, _status_transport
    _status_api, _status_transport = None, transport


def status_api() -> httpx2.AsyncClient:
    """A module-level client is safe: the runtime runs one flow attempt per
    process, and that attempt's async steps share one event loop."""
    global _status_api
    if _status_api is None:
        _status_api = httpx2.AsyncClient(
            base_url="https://status.example.com", transport=_status_transport
        )
    return _status_api


async def fetch_status(service: str) -> str:
    response = await status_api().get(f"/services/{service}")
    response.raise_for_status()
    return str(response.json()["status"])


def summarize(statuses: dict[str, str]) -> str:
    down = sorted(name for name, status in statuses.items() if status != "up")
    return f"down: {', '.join(down)}" if down else "all up"


@app.flow
async def check_services(ctx: FlowContext, services: list[str]) -> str:
    """Check each service with an async step, then summarize with a sync one."""
    statuses = {
        service: await ctx.step(
            f"status_{service}",
            fetch_status,
            service,
            retry=Retry(max_retries=2, wait_duration_ms=500),
        )
        for service in services
    }
    return await ctx.step("summarize", summarize, statuses)


@app.flow
async def publish_after_review(ctx: FlowContext, post_id: str) -> str:
    """Ask a reviewer to approve a post, then publish or archive it."""
    await ctx.step("request_review", request_review, post_id)
    # The wait has no deadline, and the flow can stop here and resume in a new
    # attempt once the reviewer answers. The reviewer's app sends
    # POST /flow-runs/{flowRunId}/signals/review with a JSON payload, such as
    # {"approved": true}, and the wait returns that payload. To try it by hand:
    #   render workflows signals send <flowRunId> review --payload='{"approved": true}'
    decision = await ctx.wait_for_signal("review")
    # A signal sent with no payload returns None, which archives the post.
    if decision and decision.get("approved"):
        return await ctx.step("publish", set_post_state, post_id, "published")
    return await ctx.step("archive", set_post_state, post_id, "archived")


def request_review(post_id: str) -> None:
    """Stand in for notifying a reviewer."""
    logger.info("Requesting a review of %s", post_id)


def set_post_state(post_id: str, state: str) -> str:
    """Stand in for a content API."""
    logger.info("Setting %s to %s", post_id, state)
    return f"{post_id}:{state}"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    app.start()
