from collections.abc import Callable
from datetime import UTC, datetime

Now = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso_timestamp(moment: datetime) -> str:
    """JavaScript's toISOString(): UTC with milliseconds and "Z" (2026-12-04T11:33:43.000Z).

    Stored timestamps sort as text, so every one must have this exact shape (the Node version writes it too).
    """
    utc = moment.astimezone(UTC)
    return f"{utc:%Y-%m-%dT%H:%M:%S}.{utc.microsecond // 1000:03d}Z"


def local_date(moment: datetime) -> str:
    """ "YYYY-MM-DD" in local time, so something done late in the evening is not dated tomorrow."""
    return moment.astimezone().strftime("%Y-%m-%d")
