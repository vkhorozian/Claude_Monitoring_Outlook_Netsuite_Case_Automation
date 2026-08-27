"""Safe dynamic SQL query builder for email search and filtering."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ALLOWED_SORT_COLUMNS = {
    "received_time",
    "subject",
    "sender_email",
    "sender_name",
    "confidence",
}

ALLOWED_AI_STATUS_FILTERS = {
    "review_required",
    "completed",
    "failed",
    "pending",
    "none",
}

FROM_EMAILS_WITH_AI = """
FROM emails
LEFT JOIN (
    SELECT a.email_id,
           a.confidence AS ai_confidence,
           a.processing_status AS ai_status,
           a.needs_human_review AS ai_needs_human_review
    FROM ai_analysis a
    INNER JOIN (
        SELECT email_id, MAX(id) AS max_id
        FROM ai_analysis
        GROUP BY email_id
    ) latest ON latest.max_id = a.id
) ai ON ai.email_id = emails.email_id
"""

SELECT_EMAILS_WITH_AI = (
    "SELECT emails.*, ai.ai_confidence, ai.ai_status, ai.ai_needs_human_review"
)

ALLOWED_DISTINCT_COLUMNS = {
    "mailbox",
    "folder",
    "sender_email",
    "sender_name",
    "importance",
    "processing_status",
}

SEARCH_COLUMNS = (
    "emails.subject",
    "emails.sender_name",
    "emails.sender_email",
    "emails.recipient",
    "emails.body_text",
)


@dataclass
class EmailQueryParams:
    """Parameters for email search, filter, sort, and pagination."""

    search: str | None = None
    is_read: bool | None = None
    has_attachments: bool | None = None
    processing_status: str | None = None
    mailbox: str | None = None
    folder: str | None = None
    importance: str | None = None
    sender_email: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    ai_status: str | None = None
    sort_by: str = "received_time"
    sort_order: str = "desc"
    page: int = 1
    page_size: int = 25

    def normalized_sort_by(self) -> str:
        if self.sort_by in ALLOWED_SORT_COLUMNS:
            return self.sort_by
        return "received_time"

    def normalized_sort_order(self) -> str:
        return "ASC" if self.sort_order.lower() == "asc" else "DESC"

    @property
    def offset(self) -> int:
        page = max(1, self.page)
        return (page - 1) * self.page_size

    def query_string(self, page: int | None = None, page_size: int | None = None) -> str:
        """Build a query string that preserves current filters for pagination."""
        from urllib.parse import urlencode

        data: dict[str, Any] = {}
        if self.search:
            data["search"] = self.search
        if self.is_read is not None:
            data["is_read"] = str(self.is_read).lower()
        if self.has_attachments is not None:
            data["has_attachments"] = str(self.has_attachments).lower()
        if self.processing_status:
            data["processing_status"] = self.processing_status
        if self.mailbox:
            data["mailbox"] = self.mailbox
        if self.folder:
            data["folder"] = self.folder
        if self.importance:
            data["importance"] = self.importance
        if self.sender_email:
            data["sender_email"] = self.sender_email
        if self.date_from:
            data["date_from"] = self.date_from
        if self.date_to:
            data["date_to"] = self.date_to
        if self.ai_status:
            data["ai_status"] = self.ai_status
        if self.sort_by and self.sort_by != "received_time":
            data["sort_by"] = self.sort_by
        if self.sort_order and self.sort_order != "desc":
            data["sort_order"] = self.sort_order
        data["page"] = page if page is not None else self.page
        size = page_size if page_size is not None else self.page_size
        if size != 25:
            data["page_size"] = size
        return urlencode(data)


class EmailQueryBuilder:
    """Builds parameterized WHERE, ORDER BY, and LIMIT clauses."""

    @staticmethod
    def build_where(params: EmailQueryParams) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        values: list[Any] = []

        if params.search:
            search_clauses = [f"{col} LIKE ?" for col in SEARCH_COLUMNS]
            clauses.append("(" + " OR ".join(search_clauses) + ")")
            term = f"%{params.search}%"
            values.extend([term] * len(SEARCH_COLUMNS))

        if params.is_read is not None:
            clauses.append("emails.is_read = ?")
            values.append(1 if params.is_read else 0)

        if params.has_attachments is not None:
            clauses.append("emails.has_attachments = ?")
            values.append(1 if params.has_attachments else 0)

        if params.processing_status:
            clauses.append("emails.processing_status = ?")
            values.append(params.processing_status)

        if params.mailbox:
            clauses.append("emails.mailbox = ?")
            values.append(params.mailbox)

        if params.folder:
            clauses.append("emails.folder = ?")
            values.append(params.folder)

        if params.importance:
            clauses.append("emails.importance = ?")
            values.append(params.importance)

        if params.sender_email:
            clauses.append("emails.sender_email = ?")
            values.append(params.sender_email)

        if params.date_from:
            clauses.append("emails.received_time >= ?")
            values.append(_normalize_date_from(params.date_from))

        if params.date_to:
            clauses.append("emails.received_time <= ?")
            values.append(_normalize_date_to(params.date_to))

        ai_status = params.ai_status if params.ai_status in ALLOWED_AI_STATUS_FILTERS else None
        if ai_status == "none":
            clauses.append("ai.ai_status IS NULL")
        elif ai_status == "pending":
            clauses.append("ai.ai_status IN (?, ?)")
            values.extend(["pending", "processing"])
        elif ai_status:
            clauses.append("ai.ai_status = ?")
            values.append(ai_status)

        clauses.append("emails.deleted_at IS NULL")

        return " WHERE " + " AND ".join(clauses), values

    @staticmethod
    def build_order_by(params: EmailQueryParams) -> str:
        sort_col = params.normalized_sort_by()
        sort_dir = params.normalized_sort_order()
        if sort_col == "confidence":
            return (
                f" ORDER BY (ai.ai_confidence IS NULL) ASC, ai.ai_confidence {sort_dir}"
            )
        return f" ORDER BY emails.{sort_col} {sort_dir}"

    @staticmethod
    def build_limit(params: EmailQueryParams) -> tuple[str, list[Any]]:
        return " LIMIT ? OFFSET ?", [params.page_size, params.offset]

    @staticmethod
    def validate_distinct_column(column: str) -> str:
        if column not in ALLOWED_DISTINCT_COLUMNS:
            raise ValueError(f"Invalid distinct column: {column!r}")
        return column


def _normalize_date_from(value: str) -> str:
    """Treat YYYY-MM-DD as the start of that day."""
    if len(value) == 10:
        return f"{value}T00:00:00"
    return value


def _normalize_date_to(value: str) -> str:
    """Treat YYYY-MM-DD as the end of that day."""
    if len(value) == 10:
        return f"{value}T23:59:59"
    return value
