"""Tests for Phase 3 AI API endpoints."""

from __future__ import annotations

import pytest

from app.ai.mock_provider import MockAIProvider
from app.ai.models import AI_STATUS_PENDING
from app.ai.worker import AIWorker
from app.config.settings import Settings
from app.database.repository import AIAnalysisRepository
from app.web.services.ai_service import AIService


@pytest.fixture
def ai_web_client(monkeypatch, populated_repository):
    """FastAPI test client with AI service wired to mock provider."""
    from fastapi.testclient import TestClient

    from app.config.settings import get_settings
    from app.web.app import create_app
    from app.web.dependencies import (
        get_ai_service,
        get_app_settings,
        get_db_connection,
        get_email_service,
        get_stats_service,
    )
    from app.web.services.email_service import EmailService
    from app.web.services.stats_service import StatsService

    monkeypatch.setenv("SQLITE_DB_PATH", str(populated_repository._db.db_path))
    settings = get_settings(reload=True)
    get_db_connection.cache_clear()

    analysis_repo = AIAnalysisRepository(populated_repository._db)
    provider = MockAIProvider(mode="success")
    worker = AIWorker(
        settings=Settings(
            ai_auto_process=False,
            max_ai_retries=3,
            ai_processing_interval=1,
            ai_confidence_threshold=0.8,
        ),
        provider=provider,
        email_repository=populated_repository,
        analysis_repository=analysis_repo,
    )
    ai_service = AIService(
        email_repository=populated_repository,
        analysis_repository=analysis_repo,
        worker=worker,
    )

    email_service = EmailService(populated_repository, settings)
    stats_service = StatsService(populated_repository, settings)

    app = create_app()
    app.dependency_overrides[get_email_service] = lambda: email_service
    app.dependency_overrides[get_stats_service] = lambda: stats_service
    app.dependency_overrides[get_ai_service] = lambda: ai_service
    app.dependency_overrides[get_app_settings] = lambda: settings
    app.state.settings = settings

    with TestClient(app) as client:
        yield client, populated_repository, analysis_repo

    app.dependency_overrides.clear()
    get_db_connection.cache_clear()


def _first_email_id(repo) -> str:
    return repo.get_many(limit=1)[0].email_id


def test_analyze_email_queues(ai_web_client):
    client, email_repo, analysis_repo = ai_web_client
    email_id = _first_email_id(email_repo)

    response = client.post(f"/api/emails/{email_id}/analyze")
    assert response.status_code == 200
    data = response.json()
    assert data["queued"] is True
    assert data["analysis_id"] is not None


def test_analyze_email_already_queued(ai_web_client):
    client, email_repo, analysis_repo = ai_web_client
    email_id = _first_email_id(email_repo)

    client.post(f"/api/emails/{email_id}/analyze")
    response = client.post(f"/api/emails/{email_id}/analyze")
    assert response.status_code == 200
    assert response.json()["queued"] is False


def test_bulk_analyze_queues_eligible(ai_web_client):
    client, email_repo, _ = ai_web_client
    ids = [e.email_id for e in email_repo.get_many(limit=3)]
    assert len(ids) >= 2

    response = client.post("/api/emails/analyze", json={"email_ids": ids})
    assert response.status_code == 200
    data = response.json()
    assert data["queued_count"] == len(ids)
    assert data["skipped_count"] == 0
    assert set(data["queued_ids"]) == set(ids)


def test_bulk_analyze_skips_already_queued(ai_web_client):
    client, email_repo, _ = ai_web_client
    ids = [e.email_id for e in email_repo.get_many(limit=2)]
    assert len(ids) == 2

    client.post(f"/api/emails/{ids[0]}/analyze")
    response = client.post("/api/emails/analyze", json={"email_ids": ids})
    assert response.status_code == 200
    data = response.json()
    assert data["queued_count"] == 1
    assert data["skipped_count"] == 1
    assert data["queued_ids"] == [ids[1]]


def test_bulk_analyze_skips_completed(ai_web_client):
    from app.ai.models import AI_STATUS_COMPLETED

    client, email_repo, analysis_repo = ai_web_client
    email_id = _first_email_id(email_repo)
    analysis_id = analysis_repo.create(email_id)
    analysis_repo.save_result(analysis_id, {"processing_status": AI_STATUS_COMPLETED})

    other = [e.email_id for e in email_repo.get_many(limit=2) if e.email_id != email_id][0]
    response = client.post(
        "/api/emails/analyze",
        json={"email_ids": [email_id, other]},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["queued_count"] == 1
    assert data["skipped_count"] == 1
    assert data["queued_ids"] == [other]


def test_analyze_email_not_found(ai_web_client):
    client, _, _ = ai_web_client
    response = client.post("/api/emails/nonexistent-id/analyze")
    assert response.status_code == 404


def test_get_analysis_not_found(ai_web_client):
    client, email_repo, _ = ai_web_client
    email_id = _first_email_id(email_repo)
    response = client.get(f"/api/emails/{email_id}/analysis")
    assert response.status_code == 404


def test_get_analysis_after_queue(ai_web_client):
    client, email_repo, analysis_repo = ai_web_client
    email_id = _first_email_id(email_repo)

    client.post(f"/api/emails/{email_id}/analyze")
    response = client.get(f"/api/emails/{email_id}/analysis")
    assert response.status_code == 200
    data = response.json()
    assert data["email_id"] == email_id
    assert data["processing_status"] == AI_STATUS_PENDING


def test_cancel_pending_analysis(ai_web_client):
    from app.ai.models import AI_STATUS_CANCELLED

    client, email_repo, analysis_repo = ai_web_client
    email_id = _first_email_id(email_repo)

    client.post(f"/api/emails/{email_id}/analyze")
    response = client.post(f"/api/emails/{email_id}/analysis/cancel")
    assert response.status_code == 200
    data = response.json()
    assert data["cancelled"] is True

    analysis = analysis_repo.get_latest_for_email(email_id)
    assert analysis.processing_status == AI_STATUS_CANCELLED


def test_cancel_analysis_nothing_to_cancel(ai_web_client):
    client, email_repo, _ = ai_web_client
    email_id = _first_email_id(email_repo)

    response = client.post(f"/api/emails/{email_id}/analysis/cancel")
    assert response.status_code == 200
    assert response.json()["cancelled"] is False


def test_cancel_analysis_not_found(ai_web_client):
    client, _, _ = ai_web_client
    response = client.post("/api/emails/nonexistent-id/analysis/cancel")
    assert response.status_code == 404


def test_requeue_after_cancel(ai_web_client):
    client, email_repo, _ = ai_web_client
    email_id = _first_email_id(email_repo)

    client.post(f"/api/emails/{email_id}/analyze")
    client.post(f"/api/emails/{email_id}/analysis/cancel")
    response = client.post(f"/api/emails/{email_id}/analyze")
    assert response.status_code == 200
    assert response.json()["queued"] is True


def test_retry_analysis(ai_web_client):
    client, email_repo, _ = ai_web_client
    email_id = _first_email_id(email_repo)

    response = client.post(f"/api/emails/{email_id}/analysis/retry")
    assert response.status_code == 200
    assert response.json()["queued"] is True


def test_ai_stats_endpoint(ai_web_client):
    client, _, _ = ai_web_client
    response = client.get("/api/ai/stats")
    assert response.status_code == 200
    data = response.json()
    assert "analyzed" in data
    assert "pending" in data
    assert "failed" in data


def test_ai_queue_endpoint(ai_web_client):
    client, email_repo, _ = ai_web_client
    email_id = _first_email_id(email_repo)
    client.post(f"/api/emails/{email_id}/analyze")

    response = client.get("/api/ai/queue")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["email_id"] == email_id


def test_patch_analysis_approve(ai_web_client):
    from app.ai.models import AI_STATUS_COMPLETED, AI_STATUS_REVIEW_REQUIRED

    client, email_repo, analysis_repo = ai_web_client
    email_id = _first_email_id(email_repo)
    analysis_id = analysis_repo.create(email_id)
    analysis_repo.save_result(
        analysis_id,
        {
            "processing_status": AI_STATUS_REVIEW_REQUIRED,
            "needs_human_review": 1,
            "confidence": 0.4,
            "customer": "Old Co",
            "summary": "Needs a look",
        },
    )

    response = client.patch(
        f"/api/emails/{email_id}/analysis",
        json={"customer": "New Co", "approve": True},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["customer"] == "New Co"
    assert data["needs_human_review"] is False
    assert data["processing_status"] == AI_STATUS_COMPLETED

    listed = client.get("/api/emails?ai_status=review_required")
    assert listed.status_code == 200
    assert listed.json()["total"] == 0


def test_patch_analysis_pending_rejected(ai_web_client):
    client, email_repo, _ = ai_web_client
    email_id = _first_email_id(email_repo)
    client.post(f"/api/emails/{email_id}/analyze")

    response = client.patch(
        f"/api/emails/{email_id}/analysis",
        json={"customer": "Nope", "approve": True},
    )
    assert response.status_code == 409


def test_patch_analysis_not_found(ai_web_client):
    client, email_repo, _ = ai_web_client
    email_id = _first_email_id(email_repo)
    response = client.patch(
        f"/api/emails/{email_id}/analysis",
        json={"approve": True},
    )
    assert response.status_code == 404


def test_events_count_endpoint(ai_web_client):
    client, _, _ = ai_web_client
    response = client.get("/api/events/count")
    assert response.status_code == 200
    assert "count" in response.json()
