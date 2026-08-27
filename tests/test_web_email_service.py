"""Tests for web email service."""

import pytest

from app.config.settings import MonitoredFolder, Settings
from app.database.query_builder import EmailQueryParams
from app.web.services.email_service import EmailNotFoundError, EmailService


@pytest.fixture
def email_service(populated_repository):
    settings = Settings(web_page_size=25)
    return EmailService(populated_repository, settings)


def test_list_emails_returns_paginated_result(email_service):
    result = email_service.list_emails(EmailQueryParams(page=1, page_size=2))
    assert result["total"] == 4
    assert len(result["items"]) == 2
    assert result["total_pages"] == 2


def test_list_emails_search(email_service):
    result = email_service.list_emails(EmailQueryParams(search="ticket"))
    assert result["total"] >= 1
    assert any("ticket" in (item["subject"] or "").lower() for item in result["items"])


def test_list_emails_filter_unread(email_service):
    result = email_service.list_emails(EmailQueryParams(is_read=False))
    assert all(not item["is_read"] for item in result["items"])


def test_list_emails_filter_attachments(email_service):
    result = email_service.list_emails(EmailQueryParams(has_attachments=True))
    assert all(item["has_attachments"] for item in result["items"])


def test_get_email_detail(email_service, sample_email_id):
    detail = email_service.get_email_detail(sample_email_id)
    assert detail["email_id"] == sample_email_id
    assert detail["subject"] == "Service ticket request"
    assert detail["display_mode"] in ("html", "text")


def test_get_email_detail_not_found(email_service):
    with pytest.raises(EmailNotFoundError):
        email_service.get_email_detail("nonexistent-id")


def test_get_conversation_messages_includes_current_in_order(email_service, repository):
    from datetime import datetime, timezone

    from app.email.models import RawEmail
    from app.email.parser import EmailParser

    parser = EmailParser()
    first = parser.parse(
        RawEmail(
            entry_id="svc-conv-1",
            store_id="store-svc",
            conversation_id="svc-thread",
            mailbox="user@example.com",
            folder="Inbox",
            sender_name="Alice",
            subject="Start",
            received_time=datetime(2026, 8, 1, 8, 0, 0, tzinfo=timezone.utc),
        )
    )
    second = parser.parse(
        RawEmail(
            entry_id="svc-conv-2",
            store_id="store-svc",
            conversation_id="svc-thread",
            mailbox="user@example.com",
            folder="Inbox",
            sender_name="Bob",
            subject="Reply",
            received_time=datetime(2026, 8, 2, 8, 0, 0, tzinfo=timezone.utc),
        )
    )
    repository.insert(first)
    repository.insert(second)

    messages = email_service.get_conversation_messages(second.email_id)
    assert [m["email_id"] for m in messages] == [first.email_id, second.email_id]
    assert messages[0]["is_current"] is False
    assert messages[1]["is_current"] is True


def test_get_conversation_messages_empty_without_conversation_id(email_service, repository):
    from app.email.models import RawEmail
    from app.email.parser import EmailParser

    email = EmailParser().parse(
        RawEmail(
            entry_id="no-conv",
            store_id="store-svc",
            conversation_id=None,
            mailbox="user@example.com",
            folder="Inbox",
            subject="Lone",
        )
    )
    repository.insert(email)
    assert email_service.get_conversation_messages(email.email_id) == []


def test_update_read_status(email_service, sample_email_id):
    updated = email_service.update_email(sample_email_id, is_read=True)
    assert updated["is_read"] is True


def test_get_filter_options(email_service):
    options = email_service.get_filter_options()
    assert "mailboxes" in options
    assert "folders" in options
    assert len(options["mailboxes"]) >= 1


def test_get_filter_options_includes_monitored_folders(populated_repository):
    settings = Settings(
        web_page_size=25,
        monitored_folders=[
            MonitoredFolder(mailbox="", folder="Plugout Support"),
            MonitoredFolder(mailbox="", folder="Inbox"),
        ],
    )
    service = EmailService(populated_repository, settings)
    options = service.get_filter_options()
    assert "Plugout Support" in options["folders"]
    assert "Inbox" in options["folders"]
