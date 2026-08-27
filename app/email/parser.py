"""Email parsing and normalization."""

from __future__ import annotations

import logging

from app.email.models import (
    PROCESSING_STATUS_FAILED,
    PROCESSING_STATUS_SUCCESS,
    NormalizedEmail,
    RawEmail,
    utc_now_iso,
)

logger = logging.getLogger(__name__)


class EmailParser:
    """Converts raw provider email data into normalized email records."""

    def parse(
        self,
        raw: RawEmail,
        processing_status: str = PROCESSING_STATUS_SUCCESS,
        error_message: str | None = None,
    ) -> NormalizedEmail:
        """Parse and normalize a raw email record."""
        self._validate_raw(raw)
        normalized = NormalizedEmail.from_raw(
            raw,
            processing_status=processing_status,
            error_message=error_message,
        )
        self._log_warnings(raw, normalized)
        return normalized

    def parse_safe(self, raw: RawEmail) -> NormalizedEmail:
        """Parse a raw email, returning a failed record instead of raising."""
        try:
            return self.parse(raw, processing_status=PROCESSING_STATUS_SUCCESS)
        except Exception as exc:
            logger.exception("Failed to parse email entry_id=%s: %s", raw.entry_id, exc)
            return self._build_failed_record(raw, str(exc))

    def _validate_raw(self, raw: RawEmail) -> None:
        if not raw.entry_id:
            raise ValueError("Raw email is missing entry_id")
        if not raw.store_id:
            raise ValueError("Raw email is missing store_id")

    def _log_warnings(self, raw: RawEmail, normalized: NormalizedEmail) -> None:
        if not raw.sender_email and not raw.sender_name:
            logger.warning(
                "Email %s has no sender information (subject=%r)",
                normalized.email_id,
                raw.subject,
            )
        if not raw.subject:
            logger.warning("Email %s has no subject", normalized.email_id)
        if raw.body_text is None and raw.body_html is None:
            logger.warning("Email %s has no body content", normalized.email_id)

    def _build_failed_record(self, raw: RawEmail, error_message: str) -> NormalizedEmail:
        now = utc_now_iso()
        entry_id = raw.entry_id or "unknown"
        store_id = raw.store_id or "unknown"

        from app.email.models import generate_email_id

        return NormalizedEmail(
            email_id=generate_email_id(store_id, entry_id),
            conversation_id=raw.conversation_id,
            mailbox=raw.mailbox,
            folder=raw.folder,
            sender_name=raw.sender_name,
            sender_email=raw.sender_email,
            recipient=raw.recipient,
            cc=raw.cc,
            subject=raw.subject,
            received_time=None,
            body_text=raw.body_text,
            body_html=raw.body_html,
            has_attachments=raw.has_attachments,
            attachment_count=raw.attachment_count,
            attachment_names="[]",
            is_read=raw.is_read,
            importance=raw.importance,
            created_at=now,
            processed_at=now,
            processing_status=PROCESSING_STATUS_FAILED,
            entry_id=raw.entry_id,
            store_id=raw.store_id,
            internet_message_id=raw.internet_message_id,
            error_message=error_message,
        )
