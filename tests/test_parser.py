"""Tests for email parser."""

import pytest

from app.email.models import PROCESSING_STATUS_FAILED, PROCESSING_STATUS_SUCCESS
from app.email.parser import EmailParser


def test_parse_normalizes_email(sample_raw_email):
    parser = EmailParser()
    result = parser.parse(sample_raw_email)
    assert result.processing_status == PROCESSING_STATUS_SUCCESS
    assert result.sender_email == "jane@example.com"
    assert result.received_time == "2026-08-18T12:00:00+00:00"


def test_parse_missing_entry_id_raises(sample_raw_email):
    parser = EmailParser()
    sample_raw_email.entry_id = ""
    with pytest.raises(ValueError, match="entry_id"):
        parser.parse(sample_raw_email)


def test_parse_missing_store_id_raises(sample_raw_email):
    parser = EmailParser()
    sample_raw_email.store_id = ""
    with pytest.raises(ValueError, match="store_id"):
        parser.parse(sample_raw_email)


def test_parse_safe_returns_failed_on_error():
    parser = EmailParser()
    from app.email.models import RawEmail

    raw = RawEmail(entry_id="", store_id="store")
    result = parser.parse_safe(raw)
    assert result.processing_status == PROCESSING_STATUS_FAILED
    assert result.error_message is not None


def test_parse_malformed_email_does_not_crash(malformed_raw_email):
    parser = EmailParser()
    result = parser.parse(malformed_raw_email)
    assert result.processing_status == PROCESSING_STATUS_SUCCESS
    assert result.sender_email is None
    assert result.subject is None
