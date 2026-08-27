"""Tests for FastAPI web API and pages."""

import pytest

from app.email.models import generate_email_id


def _seed_analysis(email_repo, email_id: str, status: str, confidence: float, needs_review: bool = False):
    from app.database.repository import AIAnalysisRepository

    analysis_repo = AIAnalysisRepository(email_repo._db)
    analysis_id = analysis_repo.create(email_id)
    analysis_repo.save_result(
        analysis_id,
        {
            "processing_status": status,
            "confidence": confidence,
            "needs_human_review": 1 if needs_review else 0,
            "customer": "Acme",
            "summary": "Seeded analysis",
        },
    )
    return analysis_id


def test_api_stats(web_client):
    response = web_client.get("/api/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 4
    assert "monitored_folder_count" in data


def test_api_list_emails(web_client):
    response = web_client.get("/api/emails")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 4
    assert len(data["items"]) <= data["page_size"]


def test_api_list_emails_pagination(web_client):
    response = web_client.get("/api/emails?page=1&page_size=50")
    assert response.status_code == 200
    data = response.json()
    assert data["page_size"] == 50
    assert len(data["items"]) <= 50
    assert len(data["items"]) == 4


def test_api_list_emails_invalid_page_size_falls_back(web_client):
    response = web_client.get("/api/emails?page_size=2")
    assert response.status_code == 200
    data = response.json()
    assert data["page_size"] == 25
    assert len(data["items"]) == 4


def test_api_search(web_client):
    response = web_client.get("/api/emails?search=ticket")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] >= 1


def test_api_filter_unread(web_client):
    response = web_client.get("/api/emails?is_read=false")
    assert response.status_code == 200
    data = response.json()
    assert all(not item["is_read"] for item in data["items"])


def test_api_get_email_detail(web_client, sample_raw_email):
    email_id = generate_email_id(sample_raw_email.store_id, sample_raw_email.entry_id)
    response = web_client.get(f"/api/emails/{email_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["email_id"] == email_id
    assert data["subject"] == "Service ticket request"


def test_api_get_email_not_found(web_client):
    response = web_client.get("/api/emails/nonexistent")
    assert response.status_code == 404


def test_api_update_read_status(web_client, sample_raw_email):
    email_id = generate_email_id(sample_raw_email.store_id, sample_raw_email.entry_id)
    response = web_client.patch(f"/api/emails/{email_id}", json={"is_read": True})
    assert response.status_code == 200
    assert response.json()["is_read"] is True


def test_api_filter_options(web_client):
    response = web_client.get("/api/filters/options")
    assert response.status_code == 200
    data = response.json()
    assert "mailboxes" in data
    assert "folders" in data


def test_page_dashboard(web_client):
    response = web_client.get("/")
    assert response.status_code == 200
    assert "Dashboard" in response.text
    assert "sandbox-bento" in response.text
    assert "sandbox-bento-lg" in response.text
    assert "folder-switcher" in response.text
    assert "Jane Doe" in response.text
    assert "Service ticket request" in response.text


def test_page_dashboard_folder_filter(web_client):
    response = web_client.get("/?folder=Inbox")
    assert response.status_code == 200
    assert "Overview for" in response.text
    assert "Inbox" in response.text
    assert 'folder-switcher-chip is-active' in response.text or "is-active" in response.text


def test_page_email_list(web_client):
    response = web_client.get("/emails")
    assert response.status_code == 200
    assert "Emails" in response.text
    assert 'id="page-size-select"' in response.text
    assert "Needs approval" in response.text
    assert ">AI</th>" in response.text or ">AI<" in response.text
    assert "Confidence" in response.text


def test_page_email_list_page_size_dropdown(web_client):
    response = web_client.get("/emails?page_size=50")
    assert response.status_code == 200
    html = response.text
    assert 'id="page-size-select"' in html
    # Each row has data-email-id on <tr> and Analyze button
    assert html.count('data-email-id="') == 8
    assert "selected>50</option>" in html.replace(" ", "").replace("\n", "")


def test_page_email_list_needs_approval_filter(web_client, populated_repository):
    emails = populated_repository.get_many()
    review_email = emails[0]
    completed_email = emails[1]
    _seed_analysis(
        populated_repository,
        review_email.email_id,
        "review_required",
        0.4,
        needs_review=True,
    )
    _seed_analysis(
        populated_repository,
        completed_email.email_id,
        "completed",
        0.92,
        needs_review=False,
    )

    response = web_client.get("/emails?ai_status=review_required")
    assert response.status_code == 200
    html = response.text
    assert 'value="review_required"' in html
    assert "selected" in html
    assert "Needs approval" in html
    assert review_email.subject in html
    assert completed_email.subject not in html
    assert "40%" in html

    api = web_client.get("/api/emails?ai_status=review_required")
    assert api.status_code == 200
    data = api.json()
    assert data["total"] == 1
    assert data["items"][0]["ai_status"] == "review_required"
    assert data["items"][0]["ai_label"] == "Needs approval"
    assert data["items"][0]["ai_confidence"] == pytest.approx(0.4)


def test_page_email_detail(web_client, sample_raw_email):
    email_id = generate_email_id(sample_raw_email.store_id, sample_raw_email.entry_id)
    response = web_client.get(f"/emails/{email_id}")
    assert response.status_code == 200
    assert "Service ticket request" in response.text
    assert "Conversation" in response.text
    assert "conversation-timeline" in response.text
    assert "Current" in response.text


def test_page_email_detail_conversation_timeline(web_client, populated_repository):
    from datetime import datetime, timezone

    from app.email.models import RawEmail
    from app.email.parser import EmailParser

    parser = EmailParser()
    first = parser.parse(
        RawEmail(
            entry_id="page-conv-1",
            store_id="store-page",
            conversation_id="page-thread",
            mailbox="user@example.com",
            folder="Inbox",
            sender_name="Alice",
            subject="Thread start",
            received_time=datetime(2026, 8, 5, 10, 0, 0, tzinfo=timezone.utc),
        )
    )
    second = parser.parse(
        RawEmail(
            entry_id="page-conv-2",
            store_id="store-page",
            conversation_id="page-thread",
            mailbox="user@example.com",
            folder="Inbox",
            sender_name="Bob",
            subject="Thread reply",
            received_time=datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc),
        )
    )
    populated_repository.insert(first)
    populated_repository.insert(second)

    response = web_client.get(f"/emails/{second.email_id}")
    assert response.status_code == 200
    assert "Thread start" in response.text
    assert "Thread reply" in response.text
    assert f'/emails/{first.email_id}' in response.text
    assert "<strong>2</strong> messages" in response.text


def test_page_email_detail_not_found(web_client):
    response = web_client.get("/emails/nonexistent")
    assert response.status_code == 404


def test_page_settings(web_client):
    response = web_client.get("/settings")
    assert response.status_code == 200
    assert "Settings" in response.text
    assert "ingestion-settings-form" in response.text
    assert 'id="save-ingestion-settings-btn"' in response.text
    assert 'id="jump-to-save-settings"' in response.text
    assert "save-settings-jump-link" in response.text
    assert 'id="ai-confidence-threshold"' in response.text
    assert 'id="ai-confidence-display"' in response.text
    assert 'id="ai-processing-interval"' in response.text
    assert 'id="ai-interval-display"' in response.text
    assert 'type="range"' in response.text
    assert "settings-ai-grid" in response.text
    assert "0.0–1.0" not in response.text


def test_api_outlook_folders(web_client):
    response = web_client.get("/api/settings/outlook-folders")
    assert response.status_code == 200
    data = response.json()
    assert "folders" in data
    assert "error" in data


def test_api_update_ingestion_settings(web_client, tmp_path, restore_ingestion_env, monkeypatch):
    from app.services.ingestion_process import SettingsReloadResult
    from app.web.dependencies import get_settings_service
    from app.web.services.settings_service import SettingsService

    env_path = tmp_path / ".env"
    service = SettingsService(env_path=env_path)
    web_client.app.dependency_overrides[get_settings_service] = lambda: service

    monkeypatch.setattr(
        "app.web.routes.api.request_settings_reload",
        lambda: SettingsReloadResult(
            status="applying",
            message="Settings saved. Applying changes...",
            ingestion_running=True,
            pid=999,
        ),
    )
    try:
        response = web_client.put(
            "/api/settings/ingestion",
            json={
                "monitored_folders": [{"mailbox": "", "folder": "Inbox"}],
                "polling_interval_seconds": 40,
                "initial_sync_period": "90d",
                "sqlite_db_path": "data/emails.db",
                "log_dir": "logs",
                "log_level": "INFO",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["saved"] is True
        assert data["restarting"] is False
        assert data["status"] == "applying"
        assert "POLLING_INTERVAL_SECONDS=40" in env_path.read_text(encoding="utf-8")
    finally:
        web_client.app.dependency_overrides.pop(get_settings_service, None)


def test_api_ingestion_status(web_client, monkeypatch):
    from app.services.ingestion_process import IngestionStatus

    monkeypatch.setattr(
        "app.web.routes.api.get_ingestion_status",
        lambda: IngestionStatus(
            status="ready",
            pid=12345,
            message="Ingestion is ready",
            running=True,
        ),
    )
    response = web_client.get("/api/settings/ingestion/status")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["pid"] == 12345
    assert data["running"] is True


def test_api_update_ingestion_settings_when_not_running_does_not_spawn(
    web_client, tmp_path, restore_ingestion_env, monkeypatch
):
    from app.web.dependencies import get_settings_service
    from app.web.services.settings_service import SettingsService
    import app.services.ingestion_process as ip

    env_path = tmp_path / ".env"
    service = SettingsService(env_path=env_path)
    web_client.app.dependency_overrides[get_settings_service] = lambda: service

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(ip, "PROJECT_ROOT", tmp_path)

    def fail_spawn():
        raise AssertionError("Save must not spawn ingestion")

    monkeypatch.setattr(ip, "start_ingestion_process", fail_spawn)

    try:
        response = web_client.put(
            "/api/settings/ingestion",
            json={
                "monitored_folders": [{"mailbox": "", "folder": "Inbox"}],
                "polling_interval_seconds": 45,
                "initial_sync_period": "90d",
                "sqlite_db_path": "data/emails.db",
                "log_dir": "logs",
                "log_level": "INFO",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["saved"] is True
        assert data["restarting"] is False
        assert data["status"] == "not_running"
        assert "start.bat" in data["message"]
        assert not ip.reload_marker_path().exists()
        assert "POLLING_INTERVAL_SECONDS=45" in env_path.read_text(encoding="utf-8")
    finally:
        web_client.app.dependency_overrides.pop(get_settings_service, None)


def test_api_update_ingestion_settings_invalid(web_client, tmp_path):
    from app.web.dependencies import get_settings_service
    from app.web.services.settings_service import SettingsService

    service = SettingsService(env_path=tmp_path / ".env")
    web_client.app.dependency_overrides[get_settings_service] = lambda: service
    try:
        response = web_client.put(
            "/api/settings/ingestion",
            json={
                "monitored_folders": [{"mailbox": "", "folder": "Inbox"}],
                "polling_interval_seconds": 1,
                "initial_sync_period": "7d",
                "sqlite_db_path": "data/emails.db",
                "log_dir": "logs",
                "log_level": "INFO",
            },
        )
        assert response.status_code == 400
    finally:
        web_client.app.dependency_overrides.pop(get_settings_service, None)


def test_page_sandbox(web_client):
    response = web_client.get("/sandbox")
    assert response.status_code == 200
    assert "Sandbox" in response.text
    assert "sandbox-layout" in response.text
    assert "Compact pills" in response.text

def test_api_list_emails_empty_filters(web_client):
    response = web_client.get("/api/emails?search=&is_read=&has_attachments=")
    assert response.status_code == 200
    assert response.json()["total"] == 4


def test_api_get_email_sanitizes_html(web_client, populated_repository):
    from app.email.models import generate_email_id
    from app.email.parser import EmailParser
    from app.email.models import RawEmail
    from datetime import datetime, timezone

    raw = RawEmail(
        entry_id="entry-xss",
        store_id="store-001",
        mailbox="user@example.com",
        folder="Inbox",
        sender_email="xss@example.com",
        subject="Unsafe HTML",
        received_time=datetime(2026, 8, 18, 9, 0, 0, tzinfo=timezone.utc),
        body_html='<p>Hello</p><script>alert("xss")</script><img src=x onerror="alert(1)">',
        body_text="Hello",
    )
    populated_repository.insert(EmailParser().parse(raw))
    email_id = generate_email_id(raw.store_id, raw.entry_id)

    response = web_client.get(f"/api/emails/{email_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["body_html"] is not None
    assert "<script>" not in data["body_html"]
    assert "onerror" not in data["body_html"]
    assert "Hello" in data["body_html"]


def test_api_invalid_page(web_client):
    response = web_client.get("/api/emails?page=0")
    assert response.status_code == 422


def test_api_delete_emails(web_client, sample_raw_email):
    email_id = generate_email_id(sample_raw_email.store_id, sample_raw_email.entry_id)
    response = web_client.post(
        "/api/emails/delete",
        json={"email_ids": [email_id]},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["deleted"] is True
    assert data["emails_deleted"] == 1
    assert email_id in data["email_ids"]
    assert 15 <= data["undo_expires_seconds"] <= 600

    assert web_client.get(f"/api/emails/{email_id}").status_code == 404
    stats = web_client.get("/api/stats").json()
    assert stats["total"] == 3


def test_api_undo_delete_emails(web_client, sample_raw_email):
    email_id = generate_email_id(sample_raw_email.store_id, sample_raw_email.entry_id)
    web_client.post("/api/emails/delete", json={"email_ids": [email_id]})
    assert web_client.get(f"/api/emails/{email_id}").status_code == 404

    undo = web_client.post("/api/emails/undo-delete", json={"email_ids": [email_id]})
    assert undo.status_code == 200
    assert undo.json()["restored"] is True
    assert web_client.get(f"/api/emails/{email_id}").status_code == 200


def test_api_purge_deleted_emails(web_client, sample_raw_email):
    email_id = generate_email_id(sample_raw_email.store_id, sample_raw_email.entry_id)
    web_client.post("/api/emails/delete", json={"email_ids": [email_id]})
    purge = web_client.post("/api/emails/purge-deleted", json={"email_ids": [email_id]})
    assert purge.status_code == 200
    assert purge.json()["purged"] is True

    undo = web_client.post("/api/emails/undo-delete", json={"email_ids": [email_id]})
    assert undo.status_code == 200
    assert undo.json()["restored"] is False


def test_api_delete_emails_empty_list_rejected(web_client):
    response = web_client.post("/api/emails/delete", json={"email_ids": []})
    assert response.status_code == 422


def test_api_delete_emails_unknown_ids(web_client):
    response = web_client.post(
        "/api/emails/delete",
        json={"email_ids": ["does-not-exist"]},
    )
    assert response.status_code == 200
    assert response.json()["deleted"] is False


def test_page_emails_has_selection_ui(web_client):
    response = web_client.get("/emails")
    assert response.status_code == 200
    assert 'id="emails-table"' in response.text
    assert 'id="select-all-emails"' in response.text
    assert 'id="delete-selected-btn"' in response.text
    assert 'id="analyze-selected-btn"' in response.text
    assert 'id="clear-selection-btn"' in response.text
    assert 'id="emails-selection-dock"' in response.text
    assert 'id="emails-undo-toast"' in response.text
    assert 'id="emails-undo-btn"' in response.text
    assert 'id="analyze-selected-dock-btn"' in response.text
    assert "email-row-actions" in response.text
    assert "email-analyze-btn" in response.text
    assert "emails-filters-grid" in response.text
    assert 'id="emails-search"' in response.text
    assert 'class="brand"' in response.text
    assert "nav-link is-active" in response.text
