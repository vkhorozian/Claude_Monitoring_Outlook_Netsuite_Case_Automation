"""Phase 4 smoke tests: pricing, validator review rules, auto-queue wiring."""

from __future__ import annotations

from app.ai.pricing import estimate_cost_usd
from app.ai.queue import AnalysisQueue
from app.ai.validator import parse_and_validate
from app.database.repository import AIAnalysisRepository
from app.services.ingestion_service import create_ingestion_service


def test_estimate_cost_uses_model_rates():
    cost = estimate_cost_usd(1_000_000, 1_000_000, model="claude-haiku-4-5-20251001")
    assert abs(cost - 6.0) < 0.001


def test_null_confidence_forces_review():
    raw = (
        '{"summary":"s","issue_description":"i","priority":"normal",'
        '"confidence":null,"needs_human_review":false,"customer":"Acme",'
        '"missing_fields":[],"ambiguities":[]}'
    )
    result = parse_and_validate(raw, confidence_threshold=0.8)
    assert result.is_valid
    assert result.needs_human_review is True


def test_create_ingestion_service_attaches_ai_queue(tmp_path, monkeypatch):
    class FakeProvider:
        def connect(self):
            return None

        def disconnect(self):
            return None

    from app.config.settings import MonitoredFolder, Settings

    db_path = tmp_path / "t.db"
    settings = Settings(
        monitored_folders=[MonitoredFolder("", "Inbox")],
        sqlite_db_path=db_path,
        ai_auto_process=True,
    )
    service = create_ingestion_service(settings, FakeProvider())
    assert service._ai_worker is not None
    assert isinstance(service._ai_worker, AnalysisQueue)
