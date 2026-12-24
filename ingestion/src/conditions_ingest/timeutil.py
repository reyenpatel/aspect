"""Timestamps are stored as UTC ISO 8601 with a trailing Z; the page converts to local time."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone

_DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?$")


def parse(value: str, utc_offset_h: float = 0.0) -> datetime:
    """Parse an ISO timestamp; one without a zone is taken to be at ``utc_offset_h``."""
    t = datetime.fromisoformat(value)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone(timedelta(hours=utc_offset_h)))
    return t.astimezone(UTC)


def iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_interval(value: str) -> tuple[datetime, int]:
    """``2026-12-23T12:00:00+00:00/PT6H`` -> (start, whole hours)."""
    start, _, dur = value.partition("/")
    m = _DURATION.match(dur)
    if not m:
        raise ValueError(f"unsupported duration {dur!r}")
    days, hours, minutes = (int(g or 0) for g in m.groups())
    return parse(start), days * 24 + hours + (1 if minutes else 0)
