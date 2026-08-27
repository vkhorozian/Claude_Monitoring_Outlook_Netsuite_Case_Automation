"""Shared test fixtures."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.database.connection import DatabaseConnection
from app.database.repository import EmailRepository
from app.email.models import RawEmail, generate_email_id

INGESTION_ENV_KEYS = (
    "MONITORED_FOLDERS",
    "POLLING_INTERVAL_SECONDS",
    "INITIAL_SYNC_PERIOD",
    "SQLITE_DB_PATH",
    "LOG_DIR",
    "LOG_LEVEL",
)


@pytest.fixture
def restore_ingestion_env():
    import os

    from app.config.settings import get_settings

    originals = {key: os.environ.get(key) for key in INGESTION_ENV_KEYS}
    yield
    for key, value in originals.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    get_settings(reload=True)


@pytest.fixture
def sample_raw_email() -> RawEmail:
    return RawEmail(
        entry_id="entry-001",
        store_id="store-001",
        conversation_id="conv-001",
        internet_message_id="<msg-001@example.com>",
        mailbox="user@example.com",
        folder="Inbox",
        sender_name="Jane Doe",
        sender_email="jane@example.com",
        recipient="support@example.com",
        cc="manager@example.com",
        subject="Service ticket request",
        received_time=datetime(2026, 8, 18, 12, 0, 0, tzinfo=timezone.utc),
        body_text="Plain text body",
        body_html="<p>HTML body</p>",
        has_attachments=True,
        attachment_count=2,
        attachment_names=["file1.pdf", "file2.png"],
        is_read=False,
        importance="high",
    )


@pytest.fixture
def minimal_raw_email() -> RawEmail:
    return RawEmail(
        entry_id="entry-min",
        store_id="store-min",
        mailbox="user@example.com",
        folder="Inbox",
    )


@pytest.fixture
def malformed_raw_email() -> RawEmail:
    return RawEmail(
        entry_id="entry-bad",
        store_id="store-bad",
        mailbox="user@example.com",
        folder="Inbox",
        sender_name=None,
        sender_email=None,
        subject=None,
        body_text=None,
        body_html=None,
    )


@pytest.fixture
def temp_db(tmp_path: Path) -> DatabaseConnection:
    db_path = tmp_path / "test_emails.db"
    db = DatabaseConnection(db_path)
    db.connect()
    yield db
    db.close()


@pytest.fixture
def repository(temp_db: DatabaseConnection) -> EmailRepository:
    return EmailRepository(temp_db)


@pytest.fixture
def sample_email_id(sample_raw_email: RawEmail) -> str:
    return generate_email_id(sample_raw_email.store_id, sample_raw_email.entry_id)


@pytest.fixture
def populated_repository(repository, sample_raw_email, minimal_raw_email):
    """Repository populated with diverse emails for web tests."""
    from app.email.parser import EmailParser

    parser = EmailParser()
    repository.insert(parser.parse(sample_raw_email))

    raw2 = RawEmail(
        entry_id="entry-002",
        store_id="store-001",
        mailbox="user@example.com",
        folder="Sent Items",
        sender_name="Bob Smith",
        sender_email="bob@example.com",
        subject="Follow up on ticket",
        received_time=datetime(2026, 8, 17, 10, 0, 0, tzinfo=timezone.utc),
        body_text="Follow up text with keyword searchable",
        is_read=True,
        importance="normal",
    )
    repository.insert(parser.parse(raw2))

    raw3 = RawEmail(
        entry_id="entry-003",
        store_id="store-001",
        mailbox="other@example.com",
        folder="Inbox",
        sender_name="Alice",
        sender_email="alice@example.com",
        subject="Failed processing email",
        received_time=datetime(2026, 8, 16, 8, 0, 0, tzinfo=timezone.utc),
        body_text="Error content",
        has_attachments=True,
        attachment_count=1,
        attachment_names=["doc.pdf"],
    )
    email3 = parser.parse(raw3)
    from app.email.models import PROCESSING_STATUS_FAILED
    email3.processing_status = PROCESSING_STATUS_FAILED
    repository.insert(email3)

    repository.insert(parser.parse(minimal_raw_email))
    return repository


@pytest.fixture
def web_client(monkeypatch, populated_repository):
    """FastAPI test client using the populated temp database."""
    from fastapi.testclient import TestClient

    from app.config.settings import get_settings
    from app.web.app import create_app
    from app.web.dependencies import get_app_settings, get_db_connection, get_email_service, get_repository, get_stats_service
    from app.web.services.email_service import EmailService
    from app.web.services.stats_service import StatsService

    monkeypatch.setenv("SQLITE_DB_PATH", str(populated_repository._db.db_path))
    settings = get_settings(reload=True)
    get_db_connection.cache_clear()

    email_service = EmailService(populated_repository, settings)
    stats_service = StatsService(populated_repository, settings)

    app = create_app()
    app.dependency_overrides[get_email_service] = lambda: email_service
    app.dependency_overrides[get_stats_service] = lambda: stats_service
    app.dependency_overrides[get_repository] = lambda: populated_repository
    app.dependency_overrides[get_app_settings] = lambda: settings
    app.state.settings = settings

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    get_db_connection.cache_clear()
