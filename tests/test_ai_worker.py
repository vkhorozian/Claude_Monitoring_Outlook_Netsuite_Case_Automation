"""Tests for the AI worker using the mock provider."""

from __future__ import annotations

import pytest

from app.ai.mock_provider import MockAIProvider
from app.ai.models import (
    AI_STATUS_CANCELLED,
    AI_STATUS_COMPLETED,
    AI_STATUS_FAILED,
    AI_STATUS_PENDING,
    AI_STATUS_PROCESSING,
    AI_STATUS_REVIEW_REQUIRED,
)
from app.ai.worker import AIWorker, estimate_cost_usd, format_cost_usd
from app.config.settings import Settings
from app.database.repository import AIAnalysisRepository, EmailRepository
from app.email.models import utc_now_iso


def _make_worker(temp_db, mode="success", max_retries=3):
    settings = Settings(
        ai_auto_process=False,
        max_ai_retries=max_retries,
        ai_processing_interval=1,
        ai_confidence_threshold=0.8,
    )
    provider = MockAIProvider(mode=mode)
    email_repo = EmailRepository(temp_db)
    analysis_repo = AIAnalysisRepository(temp_db)
    worker = AIWorker(
        settings=settings,
        provider=provider,
        email_repository=email_repo,
        analysis_repository=analysis_repo,
    )
    return worker, email_repo, analysis_repo


@pytest.fixture
def worker_with_email(populated_repository):
    """Return a worker pre-loaded with the populated email DB (same DB as emails)."""
    settings = Settings(
        ai_auto_process=False,
        max_ai_retries=3,
        ai_processing_interval=1,
        ai_confidence_threshold=0.8,
    )
    provider = MockAIProvider(mode="success")
    analysis_repo = AIAnalysisRepository(populated_repository._db)
    worker = AIWorker(
        settings=settings,
        provider=provider,
        email_repository=populated_repository,
        analysis_repository=analysis_repo,
    )
    return worker, populated_repository, analysis_repo


def _first_email_id(email_repo) -> str:
    emails = email_repo.get_many(limit=1)
    return emails[0].email_id


def test_queue_email(worker_with_email):
    worker, email_repo, analysis_repo = worker_with_email
    email_id = _first_email_id(email_repo)
    analysis_id = worker.queue_email(email_id)
    assert analysis_id is not None

    analysis = analysis_repo.get_by_id(analysis_id)
    assert analysis is not None
    assert analysis.processing_status == AI_STATUS_PENDING


def test_queue_email_no_duplicate(worker_with_email):
    worker, email_repo, analysis_repo = worker_with_email
    email_id = _first_email_id(email_repo)
    id1 = worker.queue_email(email_id)
    id2 = worker.queue_email(email_id)
    assert id1 is not None
    assert id2 is None  # already queued


def test_successful_processing(worker_with_email):
    worker, email_repo, analysis_repo = worker_with_email
    email_id = _first_email_id(email_repo)
    worker.queue_email(email_id)
    worker._process_batch()

    analysis = analysis_repo.get_latest_for_email(email_id)
    assert analysis is not None
    assert analysis.processing_status == AI_STATUS_COMPLETED
    assert analysis.priority == "high"
    assert analysis.confidence == pytest.approx(0.92)
    assert analysis.needs_human_review is False
    assert analysis.model == "mock-model"
    assert analysis.input_tokens == 100
    assert analysis.output_tokens == 200

    assert worker._session.requests == 1
    assert worker._session.completed == 1
    assert worker._session.failed == 0
    assert worker._session.input_tokens_total == 100
    assert worker._session.output_tokens_total == 200
    assert worker._session.elapsed_total_seconds >= 0


def _make_worker_for_repo(populated_repository, mode="success", max_retries=3):
    settings = Settings(
        ai_auto_process=False,
        max_ai_retries=max_retries,
        ai_processing_interval=1,
        ai_confidence_threshold=0.8,
    )
    provider = MockAIProvider(mode=mode)
    analysis_repo = AIAnalysisRepository(populated_repository._db)
    worker = AIWorker(
        settings=settings,
        provider=provider,
        email_repository=populated_repository,
        analysis_repository=analysis_repo,
    )
    return worker, analysis_repo


def test_low_confidence_triggers_review(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository, mode="low_confidence")
    email_id = _first_email_id(populated_repository)
    worker.queue_email(email_id)
    worker._process_batch()

    analysis = analysis_repo.get_latest_for_email(email_id)
    assert analysis.processing_status == AI_STATUS_REVIEW_REQUIRED
    assert analysis.needs_human_review is True


def test_invalid_json_increments_retry(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository, mode="invalid_json")
    email_id = _first_email_id(populated_repository)
    analysis_id = worker.queue_email(email_id)
    worker._process_batch()

    analysis = analysis_repo.get_by_id(analysis_id)
    assert analysis.retry_count == 1
    assert analysis.processing_status == AI_STATUS_PENDING  # not final yet


def test_max_retries_marks_failed(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository, mode="invalid_json", max_retries=2)
    email_id = _first_email_id(populated_repository)
    analysis_id = worker.queue_email(email_id)

    # Run twice; on 2nd attempt retry_count reaches max_retries=2 -> final
    worker._process_batch()
    worker._process_batch()

    analysis = analysis_repo.get_by_id(analysis_id)
    assert analysis.processing_status == AI_STATUS_FAILED
    assert analysis.retry_count == 2


def test_transient_error_retries(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository, mode="transient_error")
    email_id = _first_email_id(populated_repository)
    analysis_id = worker.queue_email(email_id)
    worker._process_batch()

    analysis = analysis_repo.get_by_id(analysis_id)
    assert analysis.retry_count == 1
    assert analysis.processing_status == AI_STATUS_PENDING


def test_fatal_error_marks_failed_immediately(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository, mode="fatal_error")
    email_id = _first_email_id(populated_repository)
    analysis_id = worker.queue_email(email_id)
    worker._process_batch()

    analysis = analysis_repo.get_by_id(analysis_id)
    assert analysis.processing_status == AI_STATUS_FAILED


def test_null_fields_response(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository, mode="null_fields")
    email_id = _first_email_id(populated_repository)
    worker.queue_email(email_id)
    worker._process_batch()

    analysis = analysis_repo.get_latest_for_email(email_id)
    assert analysis.processing_status == AI_STATUS_REVIEW_REQUIRED
    assert analysis.customer is None
    assert analysis.needs_human_review is True


def test_cancel_pending_before_processing(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository)
    email_id = _first_email_id(populated_repository)
    analysis_id = worker.queue_email(email_id)
    analysis = analysis_repo.get_by_id(analysis_id)

    analysis_repo.cancel(analysis_id)
    worker._process_one(analysis)

    result = analysis_repo.get_by_id(analysis_id)
    assert result.processing_status == AI_STATUS_CANCELLED
    assert result.summary is None


def test_cancel_during_api_call_discards_result(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository)
    email_id = _first_email_id(populated_repository)
    analysis_id = worker.queue_email(email_id)

    original_analyze = worker.provider.analyze

    def analyze_and_cancel(*args, **kwargs):
        analysis_repo.cancel(analysis_id)
        return original_analyze(*args, **kwargs)

    worker.provider.analyze = analyze_and_cancel
    worker._process_batch()

    result = analysis_repo.get_by_id(analysis_id)
    assert result.processing_status == AI_STATUS_CANCELLED
    assert result.summary is None


def test_requeue_after_cancel(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository)
    email_id = _first_email_id(populated_repository)
    analysis_id = worker.queue_email(email_id)
    analysis_repo.cancel(analysis_id)

    new_id = worker.queue_email(email_id)
    assert new_id is not None
    assert new_id != analysis_id


def test_session_counters_on_review_and_failure(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository, mode="low_confidence")
    email_id = _first_email_id(populated_repository)
    worker.queue_email(email_id)
    worker._process_batch()

    assert worker._session.requests == 1
    assert worker._session.review_required == 1
    assert worker._session.completed == 0

    worker2, analysis_repo2 = _make_worker_for_repo(
        populated_repository, mode="fatal_error"
    )
    # Use a different email so queue succeeds
    emails = populated_repository.get_many(limit=2)
    email_id2 = emails[1].email_id
    worker2.queue_email(email_id2)
    worker2._process_batch()
    assert worker2._session.failed == 1
    assert worker2._session.requests == 0  # fatal before a usable response


def test_session_counters_on_cancel_during_api(populated_repository):
    worker, analysis_repo = _make_worker_for_repo(populated_repository)
    email_id = _first_email_id(populated_repository)
    analysis_id = worker.queue_email(email_id)

    original_analyze = worker.provider.analyze

    def analyze_and_cancel(*args, **kwargs):
        analysis_repo.cancel(analysis_id)
        return original_analyze(*args, **kwargs)

    worker.provider.analyze = analyze_and_cancel
    worker._process_batch()

    assert worker._session.requests == 1
    assert worker._session.cancelled == 1
    assert worker._session.input_tokens_total == 100
    assert worker._session.output_tokens_total == 200


def test_idle_heartbeat_logs_without_pending(worker_with_email, caplog):
    import logging

    worker, _, _ = worker_with_email
    with caplog.at_level(logging.INFO, logger="app.ai.worker"):
        worker._process_batch()
    assert any("AI worker idle" in r.message for r in caplog.records)


def test_estimate_cost_helpers():
    assert estimate_cost_usd(1_000_000, 0) == pytest.approx(1.0)
    assert estimate_cost_usd(0, 1_000_000) == pytest.approx(5.0)
    assert estimate_cost_usd(1645, 412) == pytest.approx(0.003705)
    assert format_cost_usd(0.0021) == "$0.0021"
    assert format_cost_usd(0.038) == "$0.038"
