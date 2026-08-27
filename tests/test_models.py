"""Tests for email models."""

import pytest

from app.email.models import (
    PROCESSING_STATUS_FAILED,
    PROCESSING_STATUS_SUCCESS,
    NormalizedEmail,
    RawEmail,
    generate_email_id,
    utc_now_iso,
)


def test_generate_email_id_is_deterministic():
    id1 = generate_email_id("store-a", "entry-a")
    id2 = generate_email_id("store-a", "entry-a")
    id3 = generate_email_id("store-b", "entry-a")
    assert id1 == id2
    assert id1 != id3
    assert len(id1) == 64


def test_normalized_email_from_raw(sample_raw_email):
    email = NormalizedEmail.from_raw(sample_raw_email)
    assert email.email_id == generate_email_id("store-001", "entry-001")
    assert email.conversation_id == "conv-001"
    assert email.mailbox == "user@example.com"
    assert email.folder == "Inbox"
    assert email.sender_name == "Jane Doe"
    assert email.sender_email == "jane@example.com"
    assert email.subject == "Service ticket request"
    assert email.has_attachments is True
    assert email.attachment_count == 2
    assert '"file1.pdf"' in email.attachment_names
    assert email.processing_status == PROCESSING_STATUS_SUCCESS
    assert email.created_at is not None
    assert email.processed_at is not None


def test_normalized_email_invalid_status():
    with pytest.raises(ValueError, match="Invalid processing_status"):
        NormalizedEmail(
            email_id="abc",
            conversation_id=None,
            mailbox="m",
            folder="f",
            sender_name=None,
            sender_email=None,
            recipient=None,
            cc=None,
            subject=None,
            received_time=None,
            body_text=None,
            body_html=None,
            has_attachments=False,
            attachment_count=0,
            attachment_names="[]",
            is_read=False,
            importance=None,
            created_at=utc_now_iso(),
            processed_at=utc_now_iso(),
            processing_status="invalid",
        )


def test_normalized_email_to_dict_roundtrip(sample_raw_email):
    email = NormalizedEmail.from_raw(sample_raw_email)
    data = email.to_dict()
    restored = NormalizedEmail.from_row(data)
    assert restored.email_id == email.email_id
    assert restored.subject == email.subject
    assert restored.processing_status == email.processing_status


def test_raw_email_defaults():
    raw = RawEmail(entry_id="e1", store_id="s1")
    assert raw.attachment_names == []
    assert raw.has_attachments is False
    assert raw.attachment_count == 0
