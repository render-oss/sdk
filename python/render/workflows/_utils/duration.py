"""Sleep durations, parsed and checked before a flow records anything."""

from __future__ import annotations

import re
from datetime import timedelta

MIN_SLEEP_MS = 5 * 1000
MAX_SLEEP_MS = 30 * 24 * 60 * 60 * 1000
"""Checked before anything is posted, so a bad duration fails the flow with a
readable error."""

_DURATION = re.compile(r"([0-9]+)(ms|s|m|h|d)")
_UNIT_MS = {"ms": 1, "s": 1000, "m": 60_000, "h": 3_600_000, "d": 86_400_000}


def sleep_ms(duration: timedelta | str) -> int:
    """The sleep's length in whole milliseconds, checked against the limits."""
    if isinstance(duration, str):
        match = _DURATION.fullmatch(duration)
        if match is None:
            raise ValueError(
                f"Invalid duration {duration!r}: use a whole number and one of "
                f'the units ms, s, m, h or d, such as "30s", "90m" or "2d"'
            )
        duration_ms = int(match[1]) * _UNIT_MS[match[2]]
    elif isinstance(duration, timedelta):
        if duration < timedelta(0):
            raise ValueError(
                f"ctx.sleep can't sleep for a negative duration: {duration}"
            )
        # Round up, so a flow never sleeps for less than it asked.
        duration_ms = -(-duration // timedelta(milliseconds=1))
    else:
        raise TypeError(
            f"ctx.sleep takes a timedelta or a duration string such as "
            f'"30s", got {type(duration).__name__}'
        )
    if duration_ms < MIN_SLEEP_MS:
        raise ValueError(
            f"ctx.sleep({duration}): a flow must sleep for at least 5 seconds"
        )
    if duration_ms > MAX_SLEEP_MS:
        raise ValueError(f"ctx.sleep({duration}): a flow can sleep for at most 30 days")
    return duration_ms
