"""Background AI processing worker."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.ai.models import (
    AI_STATUS_CANCELLED,
    AI_STATUS_COMPLETED,
    AI_STATUS_FAILED,
    AI_STATUS_REVIEW_REQUIRED,
)
from app.ai.pricing import estimate_cost_usd, format_cost_usd
from app.ai.prompt import PROMPT_VERSION, build_system_prompt, build_user_prompt
from app.ai.provider import AIProvider, AIProviderError, AIProviderFatalError, AIResponse
from app.ai.validator import parse_and_validate
from app.ai_extensions.hooks import on_analysis_complete, prepare_system_prompt
from app.config.settings import Settings
from app.database.ops_repository import OpsRepository
from app.database.repository import AIAnalysisRepository, EmailRepository
from app.services.ai_spend_service import AISpendService

logger = logging.getLogger(__name__)


def _short_text(value: str | None, max_len: int = 48) -> str:
    text = (value or "").strip().replace("\n", " ")
    if not text:
        return "(none)"
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def _short_email_id(email_id: str) -> str:
    return email_id[:12] + "…" if len(email_id) > 12 else email_id


@dataclass
class SessionStats:
    """In-memory counters for one AI worker process lifetime."""

    requests: int = 0
    completed: int = 0
    review_required: int = 0
    failed: int = 0
    cancelled: int = 0
    input_tokens_total: int = 0
    output_tokens_total: int = 0
    elapsed_total_seconds: float = 0.0

    def record_tokens(self, input_tokens: int | None, output_tokens: int | None) -> None:
        if input_tokens:
            self.input_tokens_total += input_tokens
        if output_tokens:
            self.output_tokens_total += output_tokens

    def record_elapsed(self, seconds: float) -> None:
        self.elapsed_total_seconds += max(0.0, seconds)

    def session_line(self) -> str:
        return (
            f"session: requests={self.requests} ok={self.completed} "
            f"review={self.review_required} fail={self.failed} cancelled={self.cancelled} "
            f"tokens={self.input_tokens_total}/{self.output_tokens_total}"
        )

    def cost_total(self) -> float:
        return estimate_cost_usd(self.input_tokens_total, self.output_tokens_total)


@dataclass
class AIWorker:
    """Background worker that polls for pending AI analyses and processes them."""

    settings: Settings
    provider: AIProvider
    email_repository: EmailRepository
    analysis_repository: AIAnalysisRepository
    ops_repository: OpsRepository | None = None
    spend_service: AISpendService | None = None
    _running: bool = field(default=False, init=False)
    _session: SessionStats = field(default_factory=SessionStats, init=False)
    _idle_cycles: int = field(default=0, init=False)
    _reclaim_counter: int = field(default=0, init=False)

    def start(self) -> None:
        self._running = True
        self._refresh_runtime_settings(force_log=True)
        self._reclaim_stuck()

        while self._running:
            try:
                self._refresh_runtime_settings()
                if self._spend_paused():
                    logger.warning(
                        "AI worker paused by spend safeguard — not claiming jobs (%s)",
                        self._session.session_line(),
                    )
                else:
                    self._process_batch()
            except Exception as exc:
                logger.exception("AI worker batch error: %s", exc)

            self._reclaim_counter += 1
            if self._reclaim_counter >= 5:
                self._reclaim_stuck()
                self._reclaim_counter = 0

            if not self._running:
                break
            time.sleep(self.settings.ai_processing_interval)

        self._log_session_summary()
        logger.info("AI worker stopped")

    def stop(self) -> None:
        self._running = False

    def _refresh_runtime_settings(self, *, force_log: bool = False) -> None:
        """Reload .env-backed settings so Settings page changes apply without restart."""
        from app.config.settings import get_settings

        previous = self.settings
        fresh = get_settings(reload=True)
        self.settings = fresh
        if self.spend_service is not None:
            self.spend_service.settings = fresh

        set_model = getattr(self.provider, "set_model", None)
        if callable(set_model):
            set_model(fresh.claude_model)

        set_max_tokens = getattr(self.provider, "set_max_tokens", None)
        if callable(set_max_tokens):
            set_max_tokens(fresh.ai_max_tokens)

        changed = (
            force_log
            or previous.ai_confidence_threshold != fresh.ai_confidence_threshold
            or previous.claude_model != fresh.claude_model
            or previous.ai_max_tokens != fresh.ai_max_tokens
            or previous.max_ai_retries != fresh.max_ai_retries
            or previous.ai_processing_interval != fresh.ai_processing_interval
            or previous.ai_spend_alert_threshold_usd != fresh.ai_spend_alert_threshold_usd
            or previous.ai_spend_hard_limit_usd != fresh.ai_spend_hard_limit_usd
            or previous.ai_stuck_processing_timeout_seconds
            != fresh.ai_stuck_processing_timeout_seconds
        )
        if changed:
            logger.info(
                "AI worker settings active: model=%s max_tokens=%d confidence=%.2f "
                "retries=%d interval=%ds stuck_timeout=%ds",
                fresh.claude_model,
                fresh.ai_max_tokens,
                fresh.ai_confidence_threshold,
                fresh.max_ai_retries,
                fresh.ai_processing_interval,
                fresh.ai_stuck_processing_timeout_seconds,
            )

    def queue_email(self, email_id: str) -> int | None:
        if self.analysis_repository.email_has_pending_or_processing(email_id):
            logger.debug("Email %s already queued for AI processing", email_id)
            return None
        analysis_id = self.analysis_repository.create(email_id)
        logger.info("Queued email %s for AI analysis (analysis_id=%d)", email_id, analysis_id)
        return analysis_id

    def _spend_paused(self) -> bool:
        if self.spend_service is None:
            return False
        return self.spend_service.is_paused()

    def _reclaim_stuck(self) -> None:
        timeout = self.settings.ai_stuck_processing_timeout_seconds
        try:
            count = self.analysis_repository.reclaim_stuck_processing(timeout)
            if count:
                logger.warning("Reclaimed %d stuck AI analysis job(s)", count)
        except Exception as exc:
            logger.warning("Stuck-job reclaim failed: %s", exc)

    def _ensure_spend(self) -> AISpendService | None:
        if self.spend_service is not None:
            return self.spend_service
        if self.ops_repository is None:
            return None
        self.spend_service = AISpendService(self.settings, self.ops_repository)
        return self.spend_service

    def _record_usage(
        self,
        *,
        email_id: str,
        analysis_id: int,
        response: AIResponse | None,
        status: str,
        retry_count: int,
        error_message: str | None,
        duration_ms: int,
    ) -> None:
        spend = self._ensure_spend()
        if spend is None:
            return
        try:
            spend.record_usage(
                email_id=email_id,
                analysis_id=analysis_id,
                model=(response.model if response else self.settings.claude_model),
                prompt_version=PROMPT_VERSION,
                input_tokens=response.input_tokens if response else None,
                output_tokens=response.output_tokens if response else None,
                status=status,
                retry_count=retry_count,
                error_message=error_message,
                duration_ms=duration_ms,
                counted_toward_spend=response is not None,
            )
        except Exception as exc:
            logger.warning("Failed to persist AI usage event: %s", exc)

    def _process_batch(self) -> None:
        pending = self.analysis_repository.get_pending(limit=5)
        if not pending:
            self._idle_cycles += 1
            logger.info(
                "AI worker idle — waiting for queued analyses (%s)",
                self._session.session_line(),
            )
            return

        self._idle_cycles = 0
        logger.info("AI worker processing batch of %d", len(pending))
        for analysis in pending:
            if self._spend_paused():
                logger.warning("Spend pause hit mid-batch; stopping batch")
                break
            self._process_one(analysis)
            if self._running:
                time.sleep(0.5)

    def _process_one(self, analysis) -> None:
        analysis_id = analysis.id
        email_id = analysis.email_id
        start = datetime.now(timezone.utc)
        response: AIResponse | None = None

        if not self.analysis_repository.set_processing(analysis_id):
            logger.info("Analysis %d no longer pending; skipping", analysis_id)
            return

        email = self.email_repository.get_by_id(email_id)
        if email is None:
            logger.error("Email %s not found; marking analysis %d failed", email_id, analysis_id)
            self.analysis_repository.mark_failed(
                analysis_id,
                error_message="Email record not found",
                retry_count=analysis.retry_count,
                final=True,
            )
            elapsed = (datetime.now(timezone.utc) - start).total_seconds()
            self._record_outcome(AI_STATUS_FAILED, None, elapsed)
            self._record_usage(
                email_id=email_id,
                analysis_id=analysis_id,
                response=None,
                status="error",
                retry_count=analysis.retry_count,
                error_message="Email record not found",
                duration_ms=int(elapsed * 1000),
            )
            return

        logger.info(
            "AI processing started: analysis_id=%d subject=%r from=%s email_id=%s",
            analysis_id,
            _short_text(email.subject),
            _short_text(email.sender_email or email.sender_name, max_len=40),
            _short_email_id(email_id),
        )

        try:
            user_prompt = build_user_prompt(
                subject=email.subject,
                sender=email.sender_email or email.sender_name,
                body=email.body_text or "",
            )
            base_system = build_system_prompt(
                confidence_threshold=self.settings.ai_confidence_threshold
            )
            system_prompt = prepare_system_prompt(self.settings, base_system)
            response = self.provider.analyze(system_prompt, user_prompt)
            self._session.requests += 1
        except AIProviderFatalError as exc:
            elapsed = (datetime.now(timezone.utc) - start).total_seconds()
            logger.error(
                "Fatal AI error for analysis_id=%d email_id=%s: %s | %s",
                analysis_id,
                _short_email_id(email_id),
                exc,
                self._session.session_line(),
            )
            self.analysis_repository.mark_failed(
                analysis_id,
                error_message=str(exc),
                retry_count=analysis.retry_count + 1,
                final=True,
            )
            self._record_outcome(AI_STATUS_FAILED, None, elapsed)
            self._record_usage(
                email_id=email_id,
                analysis_id=analysis_id,
                response=None,
                status="error",
                retry_count=analysis.retry_count + 1,
                error_message=str(exc),
                duration_ms=int(elapsed * 1000),
            )
            return
        except AIProviderError as exc:
            elapsed = (datetime.now(timezone.utc) - start).total_seconds()
            retry_count = analysis.retry_count + 1
            final = retry_count >= self.settings.max_ai_retries
            logger.warning(
                "Transient AI error for analysis_id=%d email_id=%s (attempt %d/%d): %s | %s",
                analysis_id,
                _short_email_id(email_id),
                retry_count,
                self.settings.max_ai_retries,
                exc,
                self._session.session_line(),
            )
            self.analysis_repository.mark_failed(
                analysis_id,
                error_message=str(exc),
                retry_count=retry_count,
                final=final,
            )
            self._record_usage(
                email_id=email_id,
                analysis_id=analysis_id,
                response=None,
                status="error",
                retry_count=retry_count,
                error_message=str(exc),
                duration_ms=int(elapsed * 1000),
            )
            if final:
                self._record_outcome(AI_STATUS_FAILED, None, elapsed)
            else:
                self._session.record_elapsed(elapsed)
            return

        current = self.analysis_repository.get_by_id(analysis_id)
        if current is not None and current.processing_status == AI_STATUS_CANCELLED:
            elapsed = (datetime.now(timezone.utc) - start).total_seconds()
            self._record_outcome(AI_STATUS_CANCELLED, response, elapsed)
            self._record_usage(
                email_id=email_id,
                analysis_id=analysis_id,
                response=response,
                status="cancelled",
                retry_count=analysis.retry_count,
                error_message="Cancelled during processing",
                duration_ms=int(elapsed * 1000),
            )
            logger.info(
                "Analysis %d cancelled during processing; discarding result | tokens in=%s out=%s (~%s) | %s",
                analysis_id,
                response.input_tokens,
                response.output_tokens,
                format_cost_usd(
                    estimate_cost_usd(
                        response.input_tokens,
                        response.output_tokens,
                        model=response.model,
                        pricing_map=self.settings.ai_model_pricing,
                        default_input=self.settings.ai_price_input_usd_per_mtok,
                        default_output=self.settings.ai_price_output_usd_per_mtok,
                    )
                ),
                self._session.session_line(),
            )
            return

        validation = parse_and_validate(
            response.text,
            confidence_threshold=self.settings.ai_confidence_threshold,
        )

        if not validation.is_valid:
            elapsed = (datetime.now(timezone.utc) - start).total_seconds()
            logger.error(
                "AI response validation failed for analysis_id=%d email_id=%s: %s",
                analysis_id,
                _short_email_id(email_id),
                validation.errors,
            )
            retry_count = analysis.retry_count + 1
            final = retry_count >= self.settings.max_ai_retries
            self.analysis_repository.mark_failed(
                analysis_id,
                error_message="; ".join(validation.errors),
                retry_count=retry_count,
                final=final,
            )
            self._record_usage(
                email_id=email_id,
                analysis_id=analysis_id,
                response=response,
                status="error",
                retry_count=retry_count,
                error_message="; ".join(validation.errors),
                duration_ms=int(elapsed * 1000),
            )
            if final:
                self._record_outcome(AI_STATUS_FAILED, response, elapsed)
            else:
                self._session.record_tokens(response.input_tokens, response.output_tokens)
                self._session.record_elapsed(elapsed)
            return

        needs_review = validation.needs_human_review
        ready = (
            not needs_review
            and validation.confidence is not None
            and validation.confidence >= self.settings.ai_confidence_threshold
            and not validation.missing_fields
            and not validation.ambiguities
        )
        final_status = AI_STATUS_REVIEW_REQUIRED if needs_review or not ready else AI_STATUS_COMPLETED
        if final_status == AI_STATUS_COMPLETED:
            needs_review = False
        else:
            needs_review = True

        elapsed = (datetime.now(timezone.utc) - start).total_seconds()

        self.analysis_repository.save_result(
            analysis_id,
            {
                "model": response.model,
                "prompt_version": PROMPT_VERSION,
                "summary": validation.summary,
                "customer": validation.customer,
                "customer_email": validation.customer_email,
                "issue_description": validation.issue_description,
                "tasks_already_performed": validation.tasks_already_performed,
                "priority": validation.priority,
                "technician_required": (
                    1 if validation.technician_required is True
                    else (0 if validation.technician_required is False else None)
                ),
                "location": validation.location,
                "required_action": validation.required_action,
                "category": validation.category,
                "case_type": validation.case_type,
                "contact_name": validation.contact_name,
                "contact_phone": validation.contact_phone,
                "requested_date": validation.requested_date,
                "requested_time": validation.requested_time,
                "confidence": validation.confidence,
                "needs_human_review": 1 if needs_review else 0,
                "processing_status": final_status,
                "error_message": "; ".join(validation.warnings) if validation.warnings else None,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "missing_fields": validation.missing_fields_json(),
                "ambiguities": validation.ambiguities_json(),
                "routing_notes": validation.routing_notes,
                "suggested_priority_reason": validation.suggested_priority_reason,
                "project_name_hint": validation.project_name_hint,
                "customer_name_hint": validation.customer_name_hint,
                "contact_name_hint": validation.contact_name_hint,
                "ready_for_netsuite": 0,  # set true only after NS IDs resolved
            },
        )

        self._record_outcome(final_status, response, elapsed)
        self._record_usage(
            email_id=email_id,
            analysis_id=analysis_id,
            response=response,
            status="success",
            retry_count=analysis.retry_count,
            error_message=None,
            duration_ms=int(elapsed * 1000),
        )
        cost = estimate_cost_usd(
            response.input_tokens,
            response.output_tokens,
            model=response.model,
            pricing_map=self.settings.ai_model_pricing,
            default_input=self.settings.ai_price_input_usd_per_mtok,
            default_output=self.settings.ai_price_output_usd_per_mtok,
        )
        logger.info(
            "AI processing complete: analysis_id=%d status=%s confidence=%.2f\n"
            "  tokens in=%s out=%s (~%s) elapsed=%.1fs\n"
            "  %s",
            analysis_id,
            final_status,
            validation.confidence or 0.0,
            response.input_tokens,
            response.output_tokens,
            format_cost_usd(cost),
            elapsed,
            self._session.session_line(),
        )

        on_analysis_complete(
            self.settings,
            email,
            analysis_id,
            response.text,
            validation.summary,
        )

        # Auto NetSuite only when completed AND IDs already bound (rare without resolve UI)
        if final_status == AI_STATUS_COMPLETED:
            try:
                from app.services.netsuite_bridge import try_auto_create_case

                try_auto_create_case(self.settings, email_id)
            except Exception as exc:
                logger.warning("Auto NetSuite create skipped/failed: %s", exc)

    def _record_outcome(
        self,
        status: str,
        response: AIResponse | None,
        elapsed: float,
    ) -> None:
        if response is not None:
            self._session.record_tokens(response.input_tokens, response.output_tokens)
        self._session.record_elapsed(elapsed)
        if status == AI_STATUS_COMPLETED:
            self._session.completed += 1
        elif status == AI_STATUS_REVIEW_REQUIRED:
            self._session.review_required += 1
        elif status == AI_STATUS_FAILED:
            self._session.failed += 1
        elif status == AI_STATUS_CANCELLED:
            self._session.cancelled += 1

    def _log_session_summary(self) -> None:
        s = self._session
        logger.info(
            "AI worker session summary: requests=%d completed=%d review=%d failed=%d cancelled=%d\n"
            "  tokens in=%d out=%d (~%s) elapsed=%.1fs",
            s.requests,
            s.completed,
            s.review_required,
            s.failed,
            s.cancelled,
            s.input_tokens_total,
            s.output_tokens_total,
            format_cost_usd(s.cost_total()),
            s.elapsed_total_seconds,
        )
