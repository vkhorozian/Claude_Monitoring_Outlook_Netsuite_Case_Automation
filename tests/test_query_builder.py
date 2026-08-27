"""Tests for email query builder."""

import pytest

from app.database.query_builder import EmailQueryBuilder, EmailQueryParams


def test_build_where_with_search():
    params = EmailQueryParams(search="ticket")
    clause, values = EmailQueryBuilder.build_where(params)
    assert "subject LIKE ?" in clause
    assert "body_text LIKE ?" in clause
    assert values.count("%ticket%") == 5


def test_build_where_with_filters():
    params = EmailQueryParams(is_read=False, has_attachments=True, mailbox="user@example.com")
    clause, values = EmailQueryBuilder.build_where(params)
    assert "is_read = ?" in clause
    assert "has_attachments = ?" in clause
    assert "mailbox = ?" in clause
    assert 0 in values
    assert 1 in values


def test_build_where_empty():
    params = EmailQueryParams()
    clause, values = EmailQueryBuilder.build_where(params)
    # Soft-delete filter is always applied
    assert "emails.deleted_at IS NULL" in clause
    assert values == []


def test_build_where_date_range_normalizes_day_bounds():
    params = EmailQueryParams(date_from="2026-08-01", date_to="2026-08-18")
    clause, values = EmailQueryBuilder.build_where(params)
    assert "received_time >= ?" in clause
    assert "received_time <= ?" in clause
    assert values[0] == "2026-08-01T00:00:00"
    assert values[1] == "2026-08-18T23:59:59"


def test_build_order_by_default():
    params = EmailQueryParams()
    order = EmailQueryBuilder.build_order_by(params)
    assert "received_time DESC" in order


def test_build_order_by_asc():
    params = EmailQueryParams(sort_by="subject", sort_order="asc")
    order = EmailQueryBuilder.build_order_by(params)
    assert "subject ASC" in order


def test_invalid_sort_column_fallback():
    params = EmailQueryParams(sort_by="invalid_column")
    assert params.normalized_sort_by() == "received_time"


def test_validate_distinct_column():
    assert EmailQueryBuilder.validate_distinct_column("mailbox") == "mailbox"


def test_validate_distinct_column_invalid():
    with pytest.raises(ValueError, match="Invalid distinct column"):
        EmailQueryBuilder.validate_distinct_column("body_html")


def test_query_string_keeps_page_size_when_not_default():
    params = EmailQueryParams(search="ticket", page=2, page_size=50)
    qs = params.query_string()
    assert "page_size=50" in qs
    assert "search=ticket" in qs
    assert "page=2" in qs


def test_query_string_omits_default_page_size():
    params = EmailQueryParams(page=1, page_size=25)
    qs = params.query_string()
    assert "page_size" not in qs


def test_query_string_page_size_override_resets_page():
    params = EmailQueryParams(search="ticket", page=3, page_size=50)
    qs = params.query_string(page=1, page_size=75)
    assert "page=1" in qs
    assert "page_size=75" in qs
    assert "search=ticket" in qs


def test_build_where_ai_status_review_required():
    params = EmailQueryParams(ai_status="review_required")
    clause, values = EmailQueryBuilder.build_where(params)
    assert "ai.ai_status = ?" in clause
    assert "review_required" in values


def test_build_where_ai_status_pending_includes_processing():
    params = EmailQueryParams(ai_status="pending")
    clause, values = EmailQueryBuilder.build_where(params)
    assert "ai.ai_status IN (?, ?)" in clause
    assert values == ["pending", "processing"]


def test_build_where_ai_status_none():
    params = EmailQueryParams(ai_status="none")
    clause, values = EmailQueryBuilder.build_where(params)
    assert "ai.ai_status IS NULL" in clause
    assert values == []


def test_query_string_keeps_ai_status():
    params = EmailQueryParams(ai_status="review_required", page=1)
    qs = params.query_string()
    assert "ai_status=review_required" in qs


def test_build_order_by_confidence_nulls_last():
    params = EmailQueryParams(sort_by="confidence", sort_order="asc")
    order = EmailQueryBuilder.build_order_by(params)
    assert "ai.ai_confidence IS NULL" in order
    assert "ai.ai_confidence ASC" in order
