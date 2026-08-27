"""Tests for human-readable datetime formatting."""

from datetime import datetime, timezone

from app.web.datetime_format import format_human_datetime


def test_format_human_datetime_converts_iso_utc():
    result = format_human_datetime("2026-08-18T21:08:26+00:00")
    assert "Aug 18, 2026 at" in result
    assert "AM" in result or "PM" in result
    assert "T" not in result
    assert "+00:00" not in result


def test_format_human_datetime_empty():
    assert format_human_datetime(None) == "—"
    assert format_human_datetime("") == "—"


def test_format_human_datetime_invalid_returns_original():
    assert format_human_datetime("not-a-date") == "not-a-date"


def test_format_human_datetime_from_datetime_object():
    dt = datetime(2026, 8, 18, 21, 8, 26, tzinfo=timezone.utc)
    result = format_human_datetime(dt)
    assert "Aug 18, 2026 at" in result
