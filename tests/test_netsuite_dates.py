from datetime import datetime

from app.netsuite.cases import (
    match_named_option,
    match_priority_id,
    normalize_start_date,
    normalize_start_time,
)


def test_normalize_start_date_iso():
    assert normalize_start_date("2026-08-26") == "2026-08-26"


def test_normalize_start_date_tomorrow():
    ref = datetime(2026, 8, 24, 12, 0, 0)
    assert normalize_start_date("tomorrow", reference=ref) == "2026-08-25"


def test_normalize_start_date_today():
    ref = datetime(2026, 8, 24, 12, 0, 0)
    assert normalize_start_date("today", reference=ref) == "2026-08-24"


def test_normalize_start_date_invalid_returns_none():
    assert normalize_start_date("next tuesday sometime") is None


def test_normalize_start_time_simple():
    assert normalize_start_time("09:00") == "09:00"


def test_normalize_start_time_range():
    assert normalize_start_time("09:00 - 11:00") == "09:00"


CASE_TYPES = [
    {"id": "5", "name": "Warranty"},
    {"id": "6", "name": "SMA"},
    {"id": "7", "name": "Billable"},
]


def test_match_case_type_warranty_hint():
    assert match_named_option("Warranty", CASE_TYPES) == "5"


def test_match_case_type_incident_fallback():
    assert match_named_option("Incident", CASE_TYPES, fallback_names=("Warranty",)) == "7"


def test_match_priority_high():
    opts = [{"id": "1", "name": "High"}, {"id": "2", "name": "Medium"}]
    assert match_priority_id("high", opts) == "1"
    assert match_priority_id("urgent", opts) == "1"


def test_match_priority_normal():
    opts = [{"id": "1", "name": "High"}, {"id": "2", "name": "Medium"}]
    assert match_priority_id("normal", opts) == "2"
