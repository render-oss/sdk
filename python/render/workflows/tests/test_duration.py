from datetime import timedelta

import pytest

from render.workflows._utils.duration import sleep_ms


@pytest.mark.parametrize(
    "duration, duration_ms",
    [
        (timedelta(milliseconds=4999, microseconds=500), 5000),
        (timedelta(seconds=5, microseconds=1), 5001),
        (timedelta(seconds=7), 7000),
        (timedelta(days=30), 2_592_000_000),
    ],
)
def test_a_timedelta_rounds_up_to_the_millisecond(duration, duration_ms):
    assert sleep_ms(duration) == duration_ms


@pytest.mark.parametrize(
    "duration, error, match",
    [
        (60, TypeError, "takes a timedelta or a duration string"),
        (1.5, TypeError, "takes a timedelta or a duration string"),
        (None, TypeError, "takes a timedelta or a duration string"),
        (timedelta(microseconds=-1), ValueError, "negative duration"),
        (timedelta(0), ValueError, "at least 5 seconds"),
        (timedelta(milliseconds=4999), ValueError, "at least 5 seconds"),
        (timedelta(seconds=4.999), ValueError, "at least 5 seconds"),
        (timedelta(days=30, microseconds=1), ValueError, "at most 30 days"),
        (timedelta(days=31), ValueError, "at most 30 days"),
    ],
)
def test_rejects_an_invalid_timedelta(duration, error, match):
    with pytest.raises(error, match=match):
        sleep_ms(duration)


@pytest.mark.parametrize(
    "duration, duration_ms",
    [
        ("5s", 5000),
        ("5000ms", 5000),
        ("30s", 30_000),
        ("90m", 5_400_000),
        ("2d", 172_800_000),
        ("30d", 2_592_000_000),
    ],
)
def test_a_string_takes_a_whole_number_and_one_unit(duration, duration_ms):
    assert sleep_ms(duration) == duration_ms


@pytest.mark.parametrize(
    "duration", ["1h30m", "1.5h", "2 d", "-1s", "5", "", "1H", "٣s"]
)
def test_rejects_any_other_duration_string(duration):
    with pytest.raises(
        ValueError,
        match=r'use a whole number and one of the units ms, s, m, h or d, such as "30s"',
    ):
        sleep_ms(duration)


@pytest.mark.parametrize(
    "duration, match",
    [
        ("0ms", "at least 5 seconds"),
        ("4s", "at least 5 seconds"),
        ("4999ms", "at least 5 seconds"),
        ("31d", "at most 30 days"),
    ],
)
def test_rejects_a_duration_string_out_of_range(duration, match):
    with pytest.raises(ValueError, match=match):
        sleep_ms(duration)
