"""Web-layer AI service: bridges API routes to the AI worker and repository."""

from __future__ import annotations

import logging

from app.ai.models import (
    AIAnalysis,
    AI_STATUS_COMPLETED,
    AI_STATUS_PENDING,
    AI_STATUS_PROCESSING,
    AI_STATUS_REVIEW_REQUIRED,
    VALID_PRIORITIES,
)
from app.ai.worker import AIWorker
from app.database.repository import AIAnalysisRepository, EmailRepository
from app.web.schemas.email import (
    AIAnalysisResponse,
    AIAnalysisUpdateRequest,
    AIQueueResponse,
    AIStatsResponse,
)

logger = logging.getLogger(__name__)

EDITABLE_AI_STATUSES = {AI_STATUS_COMPLETED, AI_STATUS_REVIEW_REQUIRED}
EDITABLE_AI_FIELDS = (
    "summary",
    "customer",
    "customer_email",
    "issue_description",
    "tasks_already_performed",
    "priority",
    "technician_required",
    "location",
    "required_action",
    "category",
    "case_type",
    "contact_name",
    "contact_phone",
    "requested_date",
    "requested_time",
)


class AnalysisNotFoundError(Exception):
    """Raised when an email has no AI analysis to update."""


class AnalysisNotEditableError(Exception):
    """Raised when the latest analysis is still queued, failed, or cancelled."""

    def __init__(self, status: str) -> None:
        self.status = status
        super().__init__(f"Analysis cannot be edited in status {status!r}")


class AIService:
    """Handles AI analysis requests from the web API."""

    def __init__(
        self,
        email_repository: EmailRepository,
        analysis_repository: AIAnalysisRepository,
        worker: AIWorker,
    ) -> None:
        self._email_repo = email_repository
        self._analysis_repo = analysis_repository
        self._worker = worker

    def queue_analysis(self, email_id: str) -> tuple[int | None, bool]:
        """
        Queue an email for AI analysis.

        Returns (analysis_id, queued) where queued=False means it was already queued.
        """
        if self._email_repo.get_by_id(email_id) is None:
            return None, False
        analysis_id = self._worker.queue_email(email_id)
        queued = analysis_id is not None
        return analysis_id, queued

    def queue_analyses_bulk(self, email_ids: list[str]) -> dict:
        """
        Queue many emails for analysis.

        Skips ids that already have pending, processing, completed, or review_required
        latest analysis. Returns queued_count, skipped_count, queued_ids, message.
        """
        skip_statuses = {
            AI_STATUS_PENDING,
            AI_STATUS_PROCESSING,
            AI_STATUS_COMPLETED,
            AI_STATUS_REVIEW_REQUIRED,
        }
        queued_ids: list[str] = []
        skipped = 0

        for email_id in email_ids:
            if self._email_repo.get_by_id(email_id) is None:
                skipped += 1
                continue
            latest = self._analysis_repo.get_latest_for_email(email_id)
            if latest is not None and latest.processing_status in skip_statuses:
                skipped += 1
                continue
            analysis_id, queued = self.queue_analysis(email_id)
            if queued:
                queued_ids.append(email_id)
            else:
                skipped += 1

        queued_count = len(queued_ids)
        if queued_count == 0 and skipped == 0:
            message = "No emails to queue."
        elif queued_count == 0:
            message = f"Skipped {skipped} email(s) (already analyzed or queued)."
        elif skipped == 0:
            message = f"Queued {queued_count} email(s) for AI analysis."
        else:
            message = (
                f"Queued {queued_count} email(s); "
                f"skipped {skipped} (already analyzed or queued)."
            )
        return {
            "queued_count": queued_count,
            "skipped_count": skipped,
            "queued_ids": queued_ids,
            "message": message,
        }

    def get_analysis(self, email_id: str) -> AIAnalysisResponse | None:
        """Return the latest analysis for an email, or None."""
        analysis = self._analysis_repo.get_latest_for_email(email_id)
        if analysis is None:
            return None
        return _to_response(analysis)

    def cancel_analysis(self, email_id: str) -> bool:
        """Cancel the latest pending or in-flight analysis for an email."""
        if self._email_repo.get_by_id(email_id) is None:
            return False
        cancelled = self._analysis_repo.cancel_latest_for_email(email_id)
        if cancelled:
            logger.info("Cancelled AI analysis for email_id=%s", email_id)
        return cancelled

    def retry_analysis(self, email_id: str) -> tuple[int | None, bool]:
        """Create a new analysis record for retry regardless of previous state."""
        if self._email_repo.get_by_id(email_id) is None:
            return None, False
        analysis_id = self._analysis_repo.create(email_id)
        logger.info("Retry queued: email_id=%s analysis_id=%d", email_id, analysis_id)
        return analysis_id, True

    def get_stats(self, folder: str | None = None) -> AIStatsResponse:
        stats = self._analysis_repo.get_ai_stats(folder=folder)
        return AIStatsResponse(**stats)

    def get_queue(self) -> AIQueueResponse:
        items = self._analysis_repo.get_queue()
        return AIQueueResponse(
            items=[_to_response(a) for a in items],
            total=len(items),
        )

    def update_analysis(
        self,
        email_id: str,
        payload: AIAnalysisUpdateRequest,
    ) -> AIAnalysisResponse:
        """Save edited fields on the latest analysis; optionally approve it."""
        if self._email_repo.get_by_id(email_id) is None:
            raise AnalysisNotFoundError
        analysis = self._analysis_repo.get_latest_for_email(email_id)
        if analysis is None or analysis.id is None:
            raise AnalysisNotFoundError
        if analysis.processing_status not in EDITABLE_AI_STATUSES:
            raise AnalysisNotEditableError(analysis.processing_status)

        updates: dict = {}
        data = payload.model_dump(exclude_unset=True)
        approve = bool(data.pop("approve", False))
        if "priority" in data:
            raw_priority = data["priority"]
            if raw_priority is None or not str(raw_priority).strip():
                data["priority"] = None
            else:
                priority = str(raw_priority).strip().lower()
                if priority not in VALID_PRIORITIES:
                    raise ValueError(f"Invalid priority: {data['priority']!r}")
                data["priority"] = priority
        for field in EDITABLE_AI_FIELDS:
            if field not in data:
                continue
            value = data[field]
            if field == "technician_required":
                if value is True:
                    updates[field] = 1
                elif value is False:
                    updates[field] = 0
                else:
                    updates[field] = None
                continue
            if isinstance(value, str):
                stripped = value.strip()
                updates[field] = stripped or None
            else:
                updates[field] = value
        if approve:
            updates["needs_human_review"] = 0
            updates["processing_status"] = AI_STATUS_COMPLETED
        if updates:
            self._analysis_repo.save_result(analysis.id, updates)
            logger.info(
                "Updated AI analysis id=%s email_id=%s approve=%s",
                analysis.id,
                email_id,
                approve,
            )
        refreshed = self._analysis_repo.get_by_id(analysis.id)
        if refreshed is None:
            raise AnalysisNotFoundError
        if approve and refreshed.ready_for_netsuite and refreshed.ns_project_id:
            try:
                from app.config.settings import get_settings
                from app.services.netsuite_bridge import create_case_for_email

                create_case_for_email(get_settings(reload=True), email_id, source="approve")
            except Exception as exc:
                logger.warning("Approve succeeded but NetSuite create failed: %s", exc)
        return _to_response(refreshed)


def _to_response(analysis: AIAnalysis) -> AIAnalysisResponse:
    return AIAnalysisResponse(
        id=analysis.id,
        email_id=analysis.email_id,
        model=analysis.model,
        prompt_version=analysis.prompt_version,
        summary=analysis.summary,
        customer=analysis.customer,
        customer_email=analysis.customer_email,
        issue_description=analysis.issue_description,
        tasks_already_performed=analysis.tasks_already_performed,
        priority=analysis.priority,
        technician_required=analysis.technician_required,
        location=analysis.location,
        required_action=analysis.required_action,
        category=analysis.category,
        case_type=analysis.case_type,
        contact_name=analysis.contact_name,
        contact_phone=analysis.contact_phone,
        requested_date=analysis.requested_date,
        requested_time=analysis.requested_time,
        confidence=analysis.confidence,
        needs_human_review=analysis.needs_human_review,
        processing_status=analysis.processing_status,
        error_message=analysis.error_message,
        retry_count=analysis.retry_count,
        input_tokens=analysis.input_tokens,
        output_tokens=analysis.output_tokens,
        created_at=analysis.created_at,
        updated_at=analysis.updated_at,
        missing_fields=analysis.missing_fields_list(),
        ambiguities=analysis.ambiguities_list(),
        routing_notes=analysis.routing_notes,
        suggested_priority_reason=analysis.suggested_priority_reason,
        project_name_hint=analysis.project_name_hint,
        customer_name_hint=analysis.customer_name_hint,
        contact_name_hint=analysis.contact_name_hint,
        ns_project_id=analysis.ns_project_id,
        ns_customer_id=analysis.ns_customer_id,
        ns_contact_id=analysis.ns_contact_id,
        ns_priority_id=analysis.ns_priority_id,
        ns_case_type_id=analysis.ns_case_type_id,
        ns_category_id=analysis.ns_category_id,
        ns_timezone_id=analysis.ns_timezone_id,
        ready_for_netsuite=analysis.ready_for_netsuite,
    )
