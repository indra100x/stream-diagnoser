from __future__ import annotations

import time
from datetime import UTC, datetime


def utc_now() -> float:
    """Current UTC time as seconds since the Unix epoch."""
    return time.time()


def utc_iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=UTC).isoformat(timespec="milliseconds")


def parse_iso(value: str) -> float:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.timestamp()


def monotonic() -> float:
    return time.monotonic()


def safe_duration(start: float | None, end: float | None) -> float | None:
    if start is None or end is None:
        return None
    d = end - start
    return d if d >= 0 else 0.0
