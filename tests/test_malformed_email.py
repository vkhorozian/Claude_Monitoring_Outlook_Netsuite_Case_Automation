"""Tests for malformed and invalid email handling."""

from app.email.models import PROCESSING_STATUS_FAILED, PROCESSING_STATUS_SUCCESS
from app.email.parser import EmailParser


def test_malformed_email_parses_with_defaults(malformed_raw_email):
    parser = EmailParser()
    result = parser.parse(malformed_raw_email)

    assert result.processing_status == PROCESSING_STATUS_SUCCESS
    assert result.sender_name is None
    assert result.sender_email is None
    assert result.subject is None
    assert result.body_text is None
    assert result.body_html is None
    assert result.attachment_names == "[]"
    assert result.attachment_count == 0


def test_malformed_email_can_be_stored(repository, malformed_raw_email):
    parser = EmailParser()
    email = parser.parse(malformed_raw_email)
    assert repository.insert(email) is True

    retrieved = repository.get_by_id(email.email_id)
    assert retrieved is not None
    assert retrieved.subject is None


def test_parse_safe_handles_completely_invalid_raw():
    parser = EmailParser()
    from app.email.models import RawEmail

    raw = RawEmail(entry_id="", store_id="")
    result = parser.parse_safe(raw)
    assert result.processing_status == PROCESSING_STATUS_FAILED
    assert result.error_message is not None


def test_failed_email_stored_with_error_message(repository):
    parser = EmailParser()
    from app.email.models import RawEmail

    raw = RawEmail(entry_id="", store_id="store-x")
    failed = parser.parse_safe(raw)
    assert failed.processing_status == PROCESSING_STATUS_FAILED

    assert repository.insert(failed) is True
    retrieved = repository.get_by_id(failed.email_id)
    assert retrieved is not None
    assert retrieved.processing_status == PROCESSING_STATUS_FAILED
    assert retrieved.error_message is not None
