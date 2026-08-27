"""Tests for AI response validation."""

from __future__ import annotations

import json
import pytest

from app.ai.validator import parse_and_validate


def valid_payload(**overrides) -> str:
    data = {
        "summary": "Camera is offline.",
        "customer": "ACME Corp",
        "customer_email": "it@acme.example.com",
        "issue_description": "Camera 24 offline since morning.",
        "tasks_already_performed": "- Power cycle attempted",
        "priority": "high",
        "technician_required": True,
        "location": "Building A",
        "required_action": "Dispatch technician.",
        "category": "Hardware",
        "case_type": "Incident",
        "contact_name": "John",
        "contact_phone": "555-0100",
        "requested_date": "2026-08-19",
        "requested_time": "09:00",
        "confidence": 0.93,
        "needs_human_review": False,
    }
    data.update(overrides)
    return json.dumps(data)


def test_valid_response():
    result = parse_and_validate(valid_payload())
    assert result.is_valid
    assert result.priority == "high"
    assert result.confidence == pytest.approx(0.93)
    assert result.needs_human_review is False
    assert result.technician_required is True
    assert result.tasks_already_performed == "- Power cycle attempted"


def test_tasks_already_performed_list_normalized():
    result = parse_and_validate(
        valid_payload(tasks_already_performed=["Checked NVR", "Rebooted camera"])
    )
    assert result.tasks_already_performed == "- Checked NVR\n- Rebooted camera"
    assert result.customer == "ACME Corp"


def test_invalid_json():
    result = parse_and_validate("not json at all {{{")
    assert not result.is_valid
    assert any("JSON" in e for e in result.errors)


def test_wrong_json_type():
    result = parse_and_validate(json.dumps([1, 2, 3]))
    assert not result.is_valid
    assert any("object" in e for e in result.errors)


def test_unknown_priority_normalized():
    result = parse_and_validate(valid_payload(priority="critical"))
    assert result.is_valid
    assert result.priority == "unknown"
    assert any("Priority" in w for w in result.warnings)


def test_null_priority_becomes_unknown():
    result = parse_and_validate(valid_payload(priority=None))
    assert result.is_valid
    assert result.priority == "unknown"


def test_valid_priority_values():
    for p in ("low", "normal", "high", "urgent", "unknown"):
        result = parse_and_validate(valid_payload(priority=p))
        assert result.priority == p


def test_confidence_out_of_range():
    result = parse_and_validate(valid_payload(confidence=1.5))
    assert result.is_valid
    assert result.confidence is None
    assert any("Confidence" in w for w in result.warnings)


def test_confidence_zero():
    result = parse_and_validate(valid_payload(confidence=0.0))
    assert result.is_valid
    assert result.confidence == pytest.approx(0.0)


def test_confidence_invalid_string():
    result = parse_and_validate(valid_payload(confidence="very confident"))
    assert result.is_valid
    assert result.confidence is None


def test_technician_required_string():
    result = parse_and_validate(valid_payload(technician_required="yes"))
    assert result.technician_required is True


def test_technician_required_null():
    result = parse_and_validate(valid_payload(technician_required=None))
    assert result.technician_required is None


def test_needs_human_review_string_false():
    result = parse_and_validate(valid_payload(needs_human_review="false"))
    assert result.needs_human_review is False


def test_missing_required_fields_adds_warnings():
    data = {"priority": "normal", "confidence": 0.5, "needs_human_review": False}
    result = parse_and_validate(json.dumps(data))
    assert result.is_valid
    assert any("summary" in w for w in result.warnings)
    assert any("issue_description" in w for w in result.warnings)


def test_null_fields_allowed():
    data = {
        "summary": None,
        "customer": None,
        "customer_email": None,
        "issue_description": None,
        "priority": "unknown",
        "technician_required": None,
        "location": None,
        "required_action": None,
        "category": None,
        "case_type": None,
        "contact_name": None,
        "contact_phone": None,
        "requested_date": None,
        "requested_time": None,
        "confidence": 0.1,
        "needs_human_review": True,
    }
    result = parse_and_validate(json.dumps(data))
    assert result.is_valid
    assert result.summary is None
    assert result.needs_human_review is True
