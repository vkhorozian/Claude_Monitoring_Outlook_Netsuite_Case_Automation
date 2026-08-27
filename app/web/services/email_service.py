"""Email browsing and management service."""

from __future__ import annotations

import json
import math

from app.config.settings import Settings
from app.database.query_builder import EmailQueryParams
from app.database.repository import EmailRepository
from app.web.services.html_sanitizer import HtmlSanitizer


class EmailNotFoundError(Exception):
    """Raised when an email ID does not exist."""

    def __init__(self, email_id: str) -> None:
        self.email_id = email_id
        super().__init__(f"Email not found: {email_id}")


class EmailService:
    """Business logic for email list, search, detail, and updates."""

    def __init__(self, repository: EmailRepository, settings: Settings) -> None:
        self._repository = repository
        self._settings = settings

    def list_emails(self, params: EmailQueryParams) -> dict:
        """Return paginated email list with metadata."""
        if params.page_size <= 0:
            params.page_size = self._settings.web_page_size
        if params.page < 1:
            params.page = 1

        total = self._repository.search_count(params)
        items = self._repository.search(params)
        total_pages = max(1, math.ceil(total / params.page_size)) if total else 1

        return {
            "items": [self._to_summary(email) for email in items],
            "total": total,
            "page": params.page,
            "page_size": params.page_size,
            "total_pages": total_pages,
        }

    def get_email_detail(self, email_id: str) -> dict:
        """Return full email detail with sanitized body and attachments."""
        email = self._repository.get_by_id(email_id)
        if email is None:
            raise EmailNotFoundError(email_id)

        body = HtmlSanitizer.render_body(email.body_html, email.body_text)
        attachments = self._parse_attachments(email.attachment_names)

        return {
            "email_id": email.email_id,
            "conversation_id": email.conversation_id,
            "mailbox": email.mailbox,
            "folder": email.folder,
            "sender_name": email.sender_name,
            "sender_email": email.sender_email,
            "recipient": email.recipient,
            "cc": email.cc,
            "subject": email.subject,
            "received_time": email.received_time,
            "is_read": email.is_read,
            "importance": email.importance,
            "has_attachments": email.has_attachments,
            "attachment_count": email.attachment_count,
            "attachment_names": attachments,
            "processing_status": email.processing_status,
            "error_message": email.error_message,
            "internet_message_id": email.internet_message_id,
            "created_at": email.created_at,
            "processed_at": email.processed_at,
            "body_html": body["body_html"],
            "body_text": body["body_text"],
            "display_mode": body["display_mode"],
        }

    def get_conversation_messages(self, email_id: str) -> list[dict]:
        """Return chronological messages in the same Outlook conversation (includes current)."""
        email = self._repository.get_by_id(email_id)
        if email is None:
            raise EmailNotFoundError(email_id)

        conversation_id = (email.conversation_id or "").strip()
        if not conversation_id:
            return []

        messages = self._repository.list_by_conversation_id(conversation_id)
        return [
            {
                "email_id": item.email_id,
                "subject": item.subject,
                "sender_name": item.sender_name,
                "sender_email": item.sender_email,
                "received_time": item.received_time,
                "is_current": item.email_id == email_id,
            }
            for item in messages
        ]

    def update_email(self, email_id: str, is_read: bool | None = None) -> dict:
        """Update email fields in the database."""
        if not self._repository.exists(email_id):
            raise EmailNotFoundError(email_id)

        if is_read is not None:
            self._repository.update_read_status(email_id, is_read)

        return self.get_email_detail(email_id)

    def delete_emails(self, email_ids: list[str]) -> dict:
        """Soft-delete selected emails (undoable for a short window)."""
        return self._repository.delete_by_ids(email_ids)

    def undo_delete_emails(self, email_ids: list[str]) -> dict:
        """Restore soft-deleted emails."""
        return self._repository.restore_by_ids(email_ids)

    def purge_deleted_emails(self, email_ids: list[str]) -> dict:
        """Permanently remove soft-deleted emails after the undo window."""
        return self._repository.purge_deleted_by_ids(email_ids)

    def get_filter_options(self) -> dict:
        """Return distinct values for filter dropdowns."""
        mailboxes = set(self._repository.get_distinct_values("mailbox"))
        folders = set(self._repository.get_distinct_values("folder"))
        for entry in self._settings.monitored_folders:
            if entry.mailbox:
                mailboxes.add(entry.mailbox)
            if entry.folder:
                folders.add(entry.folder)
        return {
            "mailboxes": sorted(mailboxes, key=str.casefold),
            "folders": sorted(folders, key=str.casefold),
            "senders": self._repository.get_distinct_values("sender_email"),
            "importance_levels": self._repository.get_distinct_values("importance"),
            "processing_statuses": self._repository.get_distinct_values("processing_status"),
        }

    @staticmethod
    def _to_summary(row) -> dict:
        email = row.email
        ai_status = row.ai_status
        return {
            "email_id": email.email_id,
            "sender_name": email.sender_name,
            "sender_email": email.sender_email,
            "subject": email.subject,
            "received_time": email.received_time,
            "is_read": email.is_read,
            "has_attachments": email.has_attachments,
            "processing_status": email.processing_status,
            "mailbox": email.mailbox,
            "folder": email.folder,
            "importance": email.importance,
            "ai_confidence": row.ai_confidence,
            "ai_status": ai_status,
            "needs_human_review": row.ai_needs_human_review,
            "ai_label": _ai_status_label(ai_status),
        }

    @staticmethod
    def _parse_attachments(raw: str | None) -> list[str]:
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(item) for item in parsed]
        except json.JSONDecodeError:
            pass
        return []


def _ai_status_label(ai_status: str | None) -> str:
    if not ai_status:
        return "—"
    if ai_status in ("pending", "processing"):
        return "Queued"
    if ai_status == "review_required":
        return "Needs approval"
    if ai_status == "completed":
        return "Analyzed"
    if ai_status == "failed":
        return "Failed"
    if ai_status == "cancelled":
        return "Cancelled"
    return ai_status
