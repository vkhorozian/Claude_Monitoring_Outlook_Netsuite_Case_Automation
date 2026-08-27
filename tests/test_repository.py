"""Tests for email repository."""

from app.email.models import NormalizedEmail, PROCESSING_STATUS_FAILED, PROCESSING_STATUS_SUCCESS
from app.email.parser import EmailParser


def test_list_by_conversation_id_orders_and_filters(repository):
    from datetime import datetime, timezone

    from app.email.models import RawEmail
    from app.email.parser import EmailParser

    parser = EmailParser()
    older = RawEmail(
        entry_id="conv-a",
        store_id="store-c",
        conversation_id="thread-xyz",
        mailbox="user@example.com",
        folder="Inbox",
        sender_name="Alice",
        subject="Original",
        received_time=datetime(2026, 8, 10, 9, 0, 0, tzinfo=timezone.utc),
    )
    newer = RawEmail(
        entry_id="conv-b",
        store_id="store-c",
        conversation_id="thread-xyz",
        mailbox="user@example.com",
        folder="Inbox",
        sender_name="Bob",
        subject="Re: Original",
        received_time=datetime(2026, 8, 11, 9, 0, 0, tzinfo=timezone.utc),
    )
    other = RawEmail(
        entry_id="conv-other",
        store_id="store-c",
        conversation_id="thread-other",
        mailbox="user@example.com",
        folder="Inbox",
        subject="Unrelated",
        received_time=datetime(2026, 8, 12, 9, 0, 0, tzinfo=timezone.utc),
    )
    email_a = parser.parse(older)
    email_b = parser.parse(newer)
    email_other = parser.parse(other)
    repository.insert(email_a)
    repository.insert(email_b)
    repository.insert(email_other)

    thread = repository.list_by_conversation_id("thread-xyz")
    assert [e.email_id for e in thread] == [email_a.email_id, email_b.email_id]

    without_current = repository.list_by_conversation_id(
        "thread-xyz",
        exclude_email_id=email_b.email_id,
    )
    assert [e.email_id for e in without_current] == [email_a.email_id]

    assert repository.list_by_conversation_id("") == []
    assert repository.list_by_conversation_id(None) == []  # type: ignore[arg-type]
    assert repository.list_by_conversation_id("   ") == []


def test_insert_and_get_by_id(repository, sample_raw_email):
    email = EmailParser().parse(sample_raw_email)
    assert repository.insert(email) is True

    retrieved = repository.get_by_id(email.email_id)
    assert retrieved is not None
    assert retrieved.email_id == email.email_id
    assert retrieved.subject == email.subject
    assert retrieved.sender_email == email.sender_email


def test_exists(repository, sample_raw_email):
    email = EmailParser().parse(sample_raw_email)
    assert repository.exists(email.email_id) is False
    repository.insert(email)
    assert repository.exists(email.email_id) is True


def test_count(repository, sample_raw_email, minimal_raw_email):
    assert repository.count() == 0
    repository.insert(EmailParser().parse(sample_raw_email))
    repository.insert(EmailParser().parse(minimal_raw_email))
    assert repository.count() == 2


def test_get_many_with_filters(repository, sample_raw_email, minimal_raw_email):
    email1 = EmailParser().parse(sample_raw_email)
    email2 = EmailParser().parse(minimal_raw_email)
    repository.insert(email1)
    repository.insert(email2)

    results = repository.get_many(filters={"folder": "Inbox"})
    assert len(results) == 2

    results = repository.get_many(filters={"sender_email": "jane@example.com"})
    assert len(results) == 1
    assert results[0].email_id == email1.email_id


def test_get_many_with_limit(repository, sample_raw_email, minimal_raw_email):
    repository.insert(EmailParser().parse(sample_raw_email))
    repository.insert(EmailParser().parse(minimal_raw_email))
    results = repository.get_many(limit=1)
    assert len(results) == 1


def test_update_status(repository, sample_raw_email):
    email = EmailParser().parse(sample_raw_email)
    repository.insert(email)

    updated = repository.update_status(
        email.email_id,
        PROCESSING_STATUS_FAILED,
        error_message="Test error",
    )
    assert updated is True

    retrieved = repository.get_by_id(email.email_id)
    assert retrieved is not None
    assert retrieved.processing_status == PROCESSING_STATUS_FAILED
    assert retrieved.error_message == "Test error"


def test_search_and_count(repository, sample_raw_email, minimal_raw_email):
    from app.database.query_builder import EmailQueryParams
    from app.email.parser import EmailParser

    parser = EmailParser()
    repository.insert(parser.parse(sample_raw_email))
    repository.insert(parser.parse(minimal_raw_email))

    params = EmailQueryParams(search="ticket", page=1, page_size=10)
    results = repository.search(params)
    assert len(results) == 1
    assert results[0].email.subject == "Service ticket request"
    assert repository.search_count(params) == 1


def test_update_read_status(repository, sample_raw_email):
    from app.email.parser import EmailParser

    email = EmailParser().parse(sample_raw_email)
    repository.insert(email)
    assert email.is_read is False

    assert repository.update_read_status(email.email_id, True) is True
    retrieved = repository.get_by_id(email.email_id)
    assert retrieved is not None
    assert retrieved.is_read is True
