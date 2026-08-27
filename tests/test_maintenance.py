"""Tests for Settings testing tools (clear DB, manual sync)."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from app.config.settings import MonitoredFolder, Settings, get_settings
from app.database.repository import AIAnalysisRepository, EmailRepository
from app.email.models import RawEmail
from app.services.ingestion_service import IngestionService, ProcessingStats
from app.web.services.settings_service import SettingsService


@pytest.fixture
def dev_tools_enabled(monkeypatch, populated_repository):
    monkeypatch.setenv("ALLOW_DEV_TOOLS", "true")
    monkeypatch.setenv("SQLITE_DB_PATH", str(populated_repository._db.db_path))
    get_settings(reload=True)
    yield
    monkeypatch.delenv("ALLOW_DEV_TOOLS", raising=False)
    get_settings(reload=True)


def test_clear_all_testing_data(populated_repository):
    analysis_repo = AIAnalysisRepository(populated_repository._db)
    analysis_repo.create(populated_repository.get_many(limit=1)[0].email_id)

    counts = populated_repository.clear_all_testing_data()
    assert counts["emails_deleted"] == 4
    assert counts["analyses_deleted"] == 1
    assert populated_repository.get_many(limit=1) == []
    assert populated_repository.get_new_email_count() == 0


def test_settings_service_clear_database(repository, populated_repository):
    service = SettingsService()
    counts = service.clear_database(populated_repository)
    assert counts["emails_deleted"] == 4
    assert populated_repository.get_many(limit=1) == []


def test_delete_by_ids_soft_deletes_and_cancels_ai(populated_repository):
    email_id = populated_repository.get_many(limit=1)[0].email_id
    analysis_repo = AIAnalysisRepository(populated_repository._db)
    analysis_repo.create(email_id)

    counts = populated_repository.delete_by_ids([email_id])
    assert counts["emails_deleted"] == 1
    # Soft-delete keeps analysis rows for undo restore
    assert counts["analyses_deleted"] == 0
    assert populated_repository.get_by_id(email_id) is None
    latest = analysis_repo.get_latest_for_email(email_id)
    assert latest is not None
    assert latest.processing_status == "cancelled"


def test_run_sync_once_with_mock_provider(populated_repository):
    class MockProvider:
        connected = False

        def connect(self):
            self.connected = True

        def disconnect(self):
            self.connected = False

        def fetch_emails(self, mailbox, folder, since=None):
            return [
                RawEmail(
                    entry_id="entry-new",
                    store_id="store-001",
                    mailbox=mailbox or "user@example.com",
                    folder=folder,
                    subject="Brand new email",
                    received_time=datetime(2026, 8, 19, 12, 0, 0, tzinfo=timezone.utc),
                )
            ]

    settings = Settings(
        monitored_folders=[MonitoredFolder("", "Inbox")],
        initial_sync_period="7d",
    )
    provider = MockProvider()
    service = IngestionService(settings=settings, provider=provider, repository=populated_repository)
    provider.connect()
    stats = service.run_sync_once()
    assert stats.discovered == 1
    assert stats.processed == 1
    subjects = [e.subject for e in populated_repository.get_many(limit=100)]
    assert "Brand new email" in subjects


def test_api_clear_database_forbidden_without_dev_tools(web_client, monkeypatch):
    from app.config.settings import Settings

    def _settings(reload: bool = False) -> Settings:
        s = get_settings(reload=True)
        s.allow_dev_tools = False
        return s

    monkeypatch.setattr("app.web.routes.api.get_settings", _settings)
    response = web_client.post(
        "/api/settings/database/clear",
        json={"confirm": "DELETE"},
    )
    assert response.status_code == 403


def test_api_clear_database_requires_confirm(web_client, dev_tools_enabled):
    response = web_client.post(
        "/api/settings/database/clear",
        json={"confirm": "NOPE"},
    )
    assert response.status_code == 400


def test_api_clear_database_success(web_client, dev_tools_enabled):
    response = web_client.post(
        "/api/settings/database/clear",
        json={"confirm": "DELETE"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["cleared"] is True
    assert data["emails_deleted"] == 4

    stats = web_client.get("/api/stats")
    assert stats.json()["total"] == 0


def test_api_sync_now_forbidden_without_dev_tools(web_client, monkeypatch):
    from app.config.settings import Settings

    def _settings(reload: bool = False) -> Settings:
        s = get_settings(reload=True)
        s.allow_dev_tools = False
        return s

    monkeypatch.setattr("app.web.routes.api.get_settings", _settings)
    response = web_client.post("/api/settings/ingestion/sync-now")
    assert response.status_code == 403


def test_api_sync_now_success(web_client, dev_tools_enabled, monkeypatch):
    from app.web.dependencies import get_settings_service
    from app.web.services.settings_service import SettingsService

    class FakeSettingsService(SettingsService):
        def sync_from_outlook(self, settings, repository):
            return (
                ProcessingStats(discovered=10, processed=3, skipped_duplicate=7, failed=0),
                datetime(2026, 8, 12, tzinfo=timezone.utc),
            )

    web_client.app.dependency_overrides[get_settings_service] = lambda: FakeSettingsService()
    try:
        response = web_client.post("/api/settings/ingestion/sync-now")
        assert response.status_code == 200
        data = response.json()
        assert data["discovered"] == 10
        assert data["processed"] == 3
        assert data["skipped_duplicate"] == 7
        assert data["initial_sync_period"] == "7d"
    finally:
        web_client.app.dependency_overrides.pop(get_settings_service, None)
