"""Validation and normalization of raw AI responses."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from app.ai.models import (
    CRITICAL_EXTRACTION_FIELDS,
    VALID_PRIORITIES,
    RawAIResponse,
    _json_list_or_none,
)

logger = logging.getLogger(__name__)

REQUIRED_FIELDS = (
    "summary",
    "issue_description",
    "priority",
    "confidence",
    "needs_human_review",
)


@dataclass
class ValidationResult:
    raw: RawAIResponse | None
    is_valid: bool
    errors: list[str]
    warnings: list[str]

    summary: str | None = None
    customer: str | None = None
    customer_email: str | None = None
    issue_description: str | None = None
    tasks_already_performed: str | None = None
    priority: str = "unknown"
    technician_required: bool | None = None
    location: str | None = None
    required_action: str | None = None
    category: str | None = None
    case_type: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    requested_date: str | None = None
    requested_time: str | None = None
    confidence: float | None = None
    needs_human_review: bool = True
    missing_fields: list[str] = field(default_factory=list)
    ambiguities: list[str] = field(default_factory=list)
    routing_notes: str | None = None
    suggested_priority_reason: str | None = None
    project_name_hint: str | None = None
    customer_name_hint: str | None = None
    contact_name_hint: str | None = None

    def missing_fields_json(self) -> str | None:
        return _json_list_or_none(self.missing_fields)

    def ambiguities_json(self) -> str | None:
        return _json_list_or_none(self.ambiguities)


def parse_and_validate(
    raw_text: str,
    *,
    confidence_threshold: float = 0.8,
) -> ValidationResult:
    """Parse the AI response text and validate it against the schema."""
    errors: list[str] = []
    warnings: list[str] = []

    raw = raw_text.strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines).strip()

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        errors.append(f"Invalid JSON: {exc}")
        return ValidationResult(raw=None, is_valid=False, errors=errors, warnings=warnings)

    if not isinstance(data, dict):
        errors.append(f"Expected a JSON object, got {type(data).__name__}")
        return ValidationResult(raw=None, is_valid=False, errors=errors, warnings=warnings)

    parsed = RawAIResponse.from_dict(data)

    for field_name in REQUIRED_FIELDS:
        if getattr(parsed, field_name) is None:
            warnings.append(f"Required field '{field_name}' is null or missing")

    priority_raw = str(parsed.priority or "").strip().lower()
    if priority_raw in VALID_PRIORITIES:
        priority = priority_raw
    elif priority_raw:
        warnings.append(f"Priority '{parsed.priority}' is not in allowed set; using 'unknown'")
        priority = "unknown"
    else:
        priority = "unknown"

    confidence: float | None = None
    if parsed.confidence is not None:
        try:
            conf_val = float(parsed.confidence)
            if 0.0 <= conf_val <= 1.0:
                confidence = conf_val
            else:
                warnings.append(f"Confidence {conf_val} out of range [0.0, 1.0]; treating as null")
        except (TypeError, ValueError):
            warnings.append(f"Confidence '{parsed.confidence}' is not a valid number; treating as null")

    tech = parsed.technician_required
    if tech is None:
        technician_required = None
    elif isinstance(tech, bool):
        technician_required = tech
    elif isinstance(tech, int):
        technician_required = bool(tech)
    elif isinstance(tech, str):
        technician_required = tech.lower() in ("true", "yes", "1")
    else:
        technician_required = None
        warnings.append(f"technician_required value '{tech}' unrecognized; treating as null")

    nhr = parsed.needs_human_review
    if isinstance(nhr, bool):
        needs_human_review = nhr
    elif isinstance(nhr, int):
        needs_human_review = bool(nhr)
    elif isinstance(nhr, str):
        needs_human_review = nhr.lower() in ("true", "yes", "1")
    else:
        needs_human_review = True
        warnings.append("needs_human_review not parseable; defaulting to True")

    def _str_or_none(val: object) -> str | None:
        if val is None:
            return None
        if isinstance(val, list):
            items = [str(item).strip() for item in val if str(item).strip()]
            if not items:
                return None
            return "\n".join(f"- {item}" for item in items)
        s = str(val).strip()
        return s if s else None

    def _list_field(val: object) -> list[str]:
        if val is None:
            return []
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        if isinstance(val, str) and val.strip():
            try:
                parsed_list = json.loads(val)
                if isinstance(parsed_list, list):
                    return [str(x).strip() for x in parsed_list if str(x).strip()]
            except json.JSONDecodeError:
                return [val.strip()]
        return []

    missing_fields = _list_field(parsed.missing_fields)
    ambiguities = _list_field(parsed.ambiguities)

    result = ValidationResult(
        raw=parsed,
        is_valid=True,
        errors=errors,
        warnings=warnings,
        summary=_str_or_none(parsed.summary),
        customer=_str_or_none(parsed.customer),
        customer_email=_str_or_none(parsed.customer_email),
        issue_description=_str_or_none(parsed.issue_description),
        tasks_already_performed=_str_or_none(parsed.tasks_already_performed),
        priority=priority,
        technician_required=technician_required,
        location=_str_or_none(parsed.location),
        required_action=_str_or_none(parsed.required_action),
        category=_str_or_none(parsed.category),
        case_type=_str_or_none(parsed.case_type),
        contact_name=_str_or_none(parsed.contact_name),
        contact_phone=_str_or_none(parsed.contact_phone),
        requested_date=_str_or_none(parsed.requested_date),
        requested_time=_str_or_none(parsed.requested_time),
        confidence=confidence,
        needs_human_review=needs_human_review,
        missing_fields=missing_fields,
        ambiguities=ambiguities,
        routing_notes=_str_or_none(parsed.routing_notes),
        suggested_priority_reason=_str_or_none(parsed.suggested_priority_reason),
        project_name_hint=_str_or_none(parsed.project_name_hint),
        customer_name_hint=_str_or_none(parsed.customer_name_hint),
        contact_name_hint=_str_or_none(parsed.contact_name_hint),
    )

    # Force review when confidence missing or below threshold
    if result.confidence is None:
        result.needs_human_review = True
        result.warnings.append("Confidence missing; forcing human review")
        if "confidence" not in result.missing_fields:
            result.missing_fields.append("confidence")
    elif result.confidence < confidence_threshold:
        result.needs_human_review = True

    for critical in CRITICAL_EXTRACTION_FIELDS:
        if getattr(result, critical, None) in (None, "", "unknown"):
            if critical not in result.missing_fields:
                result.missing_fields.append(critical)
            result.needs_human_review = True

    if result.ambiguities:
        result.needs_human_review = True

    if result.warnings:
        logger.debug("AI response validation warnings: %s", result.warnings)

    return result
