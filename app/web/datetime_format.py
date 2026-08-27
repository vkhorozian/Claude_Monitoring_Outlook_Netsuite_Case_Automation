"""Human-readable datetime formatting for the web UI."""

from __future__ import annotations

from datetime import datetime, timezone


def format_human_datetime(value: object) -> str:
    """Convert an ISO datetime string or datetime to a local readable value.

    Example: Aug 18, 2026 at 5:08 PM
    """
    if value is None or value == "":
        return "—"

    parsed = _parse_datetime(value)
    if parsed is None:
        return str(value)

    local = parsed.astimezone()
    hour_minute = local.strftime("%I:%M %p").lstrip("0")
    return f"{local.strftime('%b')} {local.day}, {local.year} at {hour_minute}"


def _parse_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt
