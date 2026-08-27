"""Pandas DataFrame processing for email records."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

from app.database.repository import EmailRepository
from app.email.models import NormalizedEmail

# Column order matching database schema for consistency
EMAIL_COLUMNS = [
    "email_id",
    "conversation_id",
    "mailbox",
    "folder",
    "sender_name",
    "sender_email",
    "recipient",
    "cc",
    "subject",
    "received_time",
    "body_text",
    "body_html",
    "has_attachments",
    "attachment_count",
    "attachment_names",
    "is_read",
    "importance",
    "created_at",
    "processed_at",
    "processing_status",
    "entry_id",
    "store_id",
    "internet_message_id",
    "error_message",
]


class DataFrameProcessor:
    """Converts normalized email records to and from Pandas DataFrames."""

    @staticmethod
    def records_to_dataframe(emails: list[NormalizedEmail]) -> pd.DataFrame:
        """Convert a list of normalized emails to a DataFrame with consistent columns."""
        if not emails:
            return pd.DataFrame(columns=EMAIL_COLUMNS)

        records = [email.to_dict() for email in emails]
        df = pd.DataFrame(records)

        for column in EMAIL_COLUMNS:
            if column not in df.columns:
                df[column] = None

        df = df[EMAIL_COLUMNS]
        df = DataFrameProcessor._apply_dtypes(df)
        return df

    @staticmethod
    def dataframe_from_repository(
        repository: EmailRepository,
        filters: dict[str, Any] | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> pd.DataFrame:
        """Load emails from the repository into a DataFrame."""
        emails = repository.get_many(filters=filters, limit=limit, offset=offset)
        return DataFrameProcessor.records_to_dataframe(emails)

    @staticmethod
    def _apply_dtypes(df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df["has_attachments"] = df["has_attachments"].astype(bool)
        df["is_read"] = df["is_read"].astype(bool)
        df["attachment_count"] = pd.to_numeric(df["attachment_count"], errors="coerce").fillna(0).astype(int)

        for col in ("received_time", "created_at", "processed_at"):
            df[col] = pd.to_datetime(df[col], errors="coerce", utc=True)

        return df

    @staticmethod
    def attachment_names_to_list(value: str | None) -> list[str]:
        """Parse attachment_names JSON string to a Python list."""
        if not value:
            return []
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [str(item) for item in parsed]
        except json.JSONDecodeError:
            pass
        return []
