"""Tests for Outlook datetime conversion used during polling."""

from datetime import datetime, timezone

from app.email.outlook_provider import OutlookEmailProvider


def test_outlook_datetime_treats_fake_utc_as_local_wall_clock():
    """pywin32 labels local Outlook times as UTC+00:00."""
    wall_clock = datetime(2026, 8, 18, 17, 8, 26)
    fake_utc = wall_clock.replace(tzinfo=timezone.utc)

    converted = OutlookEmailProvider._outlook_datetime_to_utc(fake_utc)
    expected = wall_clock.astimezone(timezone.utc)

    assert converted == expected
    # Must not keep 17:08 as real UTC when the local clock is not UTC.
    if datetime.now().astimezone().utcoffset() != timezone.utc.utcoffset(None):
        assert converted != fake_utc


def test_outlook_datetime_naive_is_local():
    wall_clock = datetime(2026, 8, 18, 17, 8, 26)
    converted = OutlookEmailProvider._outlook_datetime_to_utc(wall_clock)
    assert converted == wall_clock.astimezone(timezone.utc)
