"""Email data models."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


PROCESSING_STATUS_SUCCESS = "success"
PROCESSING_STATUS_FAILED = "failed"
PROCESSING_STATUS_SKIPPED_DUPLICATE = "skipped_duplicate"
PROCESSING_STATUS_PENDING = "pending"

VALID_PROCESSING_STATUSES = {
    PROCESSING_STATUS_SUCCESS,
    PROCESSING_STATUS_FAILED,
    PROCESSING_STATUS_SKIPPED_DUPLICATE,
    PROCESSING_STATUS_PENDING,
}


def generate_email_id(store_id: str, entry_id: str) -> str:
    """Generate a stable unique email ID from Outlook store and entry IDs."""
    composite = f"{store_id}|{entry_id}"
    return hashlib.sha256(composite.encode("utf-8")).hexdigest()


def utc_now_iso() -> str:
    """Return current UTC time as ISO 8601 string."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class RawEmail:
    """Provider-agnostic raw email data extracted from an email source."""

    entry_id: str
    store_id: str
    conversation_id: str | None = None
    internet_message_id: str | None = None
    mailbox: str = ""
    folder: str = ""
    sender_name: str | None = None
    sender_email: str | None = None
    recipient: str | None = None
    cc: str | None = None
    subject: str | None = None
    received_time: datetime | None = None
    body_text: str | None = None
    body_html: str | None = None
    has_attachments: bool = False
    attachment_count: int = 0
    attachment_names: list[str] = field(default_factory=list)
    is_read: bool = False
    importance: str | None = None


@dataclass
class NormalizedEmail:
    """Normalized email record ready for storage and processing."""

    email_id: str
    conversation_id: str | None
    mailbox: str
    folder: str
    sender_name: str | None
    sender_email: str | None
    recipient: str | None
    cc: str | None
    subject: str | None
    received_time: str | None
    body_text: str | None
    body_html: str | None
    has_attachments: bool
    attachment_count: int
    attachment_names: str
    is_read: bool
    importance: str | None
    created_at: str
    processed_at: str
    processing_status: str
    entry_id: str | None = None
    store_id: str | None = None
    internet_message_id: str | None = None
    error_message: str | None = None

    def __post_init__(self) -> None:
        if self.processing_status not in VALID_PROCESSING_STATUSES:
            raise ValueError(f"Invalid processing_status: {self.processing_status!r}")

    @classmethod
    def from_raw(
        cls,
        raw: RawEmail,
        processing_status: str = PROCESSING_STATUS_SUCCESS,
        error_message: str | None = None,
    ) -> NormalizedEmail:
        """Create a normalized email from raw provider data."""
        now = utc_now_iso()
        email_id = generate_email_id(raw.store_id, raw.entry_id)

        return cls(
            email_id=email_id,
            conversation_id=raw.conversation_id,
            mailbox=raw.mailbox,
            folder=raw.folder,
            sender_name=raw.sender_name,
            sender_email=raw.sender_email,
            recipient=raw.recipient,
            cc=raw.cc,
            subject=raw.subject,
            received_time=_format_datetime(raw.received_time),
            body_text=raw.body_text,
            body_html=raw.body_html,
            has_attachments=raw.has_attachments,
            attachment_count=raw.attachment_count,
            attachment_names=json.dumps(raw.attachment_names),
            is_read=raw.is_read,
            importance=raw.importance,
            created_at=now,
            processed_at=now,
            processing_status=processing_status,
            entry_id=raw.entry_id,
            store_id=raw.store_id,
            internet_message_id=raw.internet_message_id,
            error_message=error_message,
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert to a dictionary suitable for database insertion."""
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> NormalizedEmail:
        """Create a NormalizedEmail from a database row dictionary."""
        return cls(
            email_id=row["email_id"],
            conversation_id=row.get("conversation_id"),
            mailbox=row.get("mailbox", ""),
            folder=row.get("folder", ""),
            sender_name=row.get("sender_name"),
            sender_email=row.get("sender_email"),
            recipient=row.get("recipient"),
            cc=row.get("cc"),
            subject=row.get("subject"),
            received_time=row.get("received_time"),
            body_text=row.get("body_text"),
            body_html=row.get("body_html"),
            has_attachments=bool(row.get("has_attachments")),
            attachment_count=int(row.get("attachment_count") or 0),
            attachment_names=row.get("attachment_names") or "[]",
            is_read=bool(row.get("is_read")),
            importance=row.get("importance"),
            created_at=row.get("created_at", utc_now_iso()),
            processed_at=row.get("processed_at", utc_now_iso()),
            processing_status=row.get("processing_status", PROCESSING_STATUS_SUCCESS),
            entry_id=row.get("entry_id"),
            store_id=row.get("store_id"),
            internet_message_id=row.get("internet_message_id"),
            error_message=row.get("error_message"),
        )


def _format_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.replace(microsecond=0).isoformat()
