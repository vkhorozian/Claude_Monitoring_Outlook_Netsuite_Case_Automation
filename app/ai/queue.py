"""Lightweight queue helper for ingest auto-process (no Claude client required)."""

from __future__ import annotations

import logging

from app.database.repository import AIAnalysisRepository

logger = logging.getLogger(__name__)


class AnalysisQueue:
    """Queue emails for AI analysis via the shared SQLite table."""

    def __init__(self, analysis_repository: AIAnalysisRepository) -> None:
        self._repo = analysis_repository

    def queue_email(self, email_id: str) -> int | None:
        if self._repo.email_has_pending_or_processing(email_id):
            logger.debug("Email %s already queued for AI", email_id)
            return None
        analysis_id = self._repo.create(email_id)
        logger.info("Auto-queued email %s for AI (analysis_id=%d)", email_id, analysis_id)
        return analysis_id
