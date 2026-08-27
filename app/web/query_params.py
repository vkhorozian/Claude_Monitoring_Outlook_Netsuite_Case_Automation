"""Shared query-parameter parsing for HTML and API routes."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Query

from app.config.settings import Settings
from app.database.query_builder import EmailQueryParams
from app.web.dependencies import get_app_settings

ALLOWED_PAGE_SIZES = {25, 50, 75, 100}


def _empty_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _parse_optional_bool(value: str | None) -> bool | None:
    parsed = _empty_to_none(value)
    if parsed is None:
        return None
    lowered = parsed.lower()
    if lowered in ("true", "1", "yes"):
        return True
    if lowered in ("false", "0", "no"):
        return False
    raise HTTPException(status_code=422, detail=f"Invalid boolean value: {value!r}")


def build_query_params(
    search: str | None = None,
    is_read: str | None = None,
    has_attachments: str | None = None,
    processing_status: str | None = None,
    mailbox: str | None = None,
    folder: str | None = None,
    importance: str | None = None,
    sender_email: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    ai_status: str | None = None,
    sort_by: str = "received_time",
    sort_order: str = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int | None = None,
    settings: Settings = Depends(get_app_settings),
) -> EmailQueryParams:
    """Parse list/search query parameters, treating empty form values as unset."""
    resolved_size = settings.web_page_size
    if page_size in ALLOWED_PAGE_SIZES:
        resolved_size = page_size
    return EmailQueryParams(
        search=_empty_to_none(search),
        is_read=_parse_optional_bool(is_read),
        has_attachments=_parse_optional_bool(has_attachments),
        processing_status=_empty_to_none(processing_status),
        mailbox=_empty_to_none(mailbox),
        folder=_empty_to_none(folder),
        importance=_empty_to_none(importance),
        sender_email=_empty_to_none(sender_email),
        date_from=_empty_to_none(date_from),
        date_to=_empty_to_none(date_to),
        ai_status=_empty_to_none(ai_status),
        sort_by=sort_by or "received_time",
        sort_order=sort_order or "desc",
        page=page,
        page_size=resolved_size,
    )
