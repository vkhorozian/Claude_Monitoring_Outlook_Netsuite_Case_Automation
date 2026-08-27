"""Data models for AI analysis results."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

# Controlled set of allowed priority values
VALID_PRIORITIES = {"low", "normal", "high", "urgent", "unknown"}

# Controlled set of processing states
AI_STATUS_PENDING = "pending"
AI_STATUS_PROCESSING = "processing"
AI_STATUS_COMPLETED = "completed"
AI_STATUS_FAILED = "failed"
AI_STATUS_REVIEW_REQUIRED = "review_required"
AI_STATUS_CANCELLED = "cancelled"

VALID_AI_STATUSES = {
    AI_STATUS_PENDING,
    AI_STATUS_PROCESSING,
    AI_STATUS_COMPLETED,
    AI_STATUS_FAILED,
    AI_STATUS_REVIEW_REQUIRED,
    AI_STATUS_CANCELLED,
}

# Fields that must be present (non-null) for auto NetSuite without human resolve
CRITICAL_EXTRACTION_FIELDS = (
    "summary",
    "issue_description",
    "priority",
    "customer",
)


def _json_list_or_none(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, str):
        s = val.strip()
        return s if s else None
    if isinstance(val, list):
        items = [str(x).strip() for x in val if str(x).strip()]
        return json.dumps(items) if items else None
    return json.dumps([str(val)])


def _parse_json_list(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, list):
        return [str(x) for x in val]
    if isinstance(val, str) and val.strip():
        try:
            parsed = json.loads(val)
            if isinstance(parsed, list):
                return [str(x) for x in parsed]
        except json.JSONDecodeError:
            return [val]
    return []


@dataclass
class AIAnalysis:
    """Represents one AI analysis record for an email."""

    id: int | None
    email_id: str
    model: str | None
    prompt_version: str | None
    summary: str | None
    customer: str | None
    customer_email: str | None
    issue_description: str | None
    tasks_already_performed: str | None
    priority: str | None
    technician_required: bool | None
    location: str | None
    required_action: str | None
    category: str | None
    case_type: str | None
    contact_name: str | None
    contact_phone: str | None
    requested_date: str | None
    requested_time: str | None
    confidence: float | None
    needs_human_review: bool
    processing_status: str
    error_message: str | None
    retry_count: int
    input_tokens: int | None
    output_tokens: int | None
    created_at: str
    updated_at: str
    missing_fields: str | None = None
    ambiguities: str | None = None
    routing_notes: str | None = None
    suggested_priority_reason: str | None = None
    project_name_hint: str | None = None
    customer_name_hint: str | None = None
    contact_name_hint: str | None = None
    ns_project_id: str | None = None
    ns_customer_id: str | None = None
    ns_contact_id: str | None = None
    ns_priority_id: str | None = None
    ns_case_type_id: str | None = None
    ns_category_id: str | None = None
    ns_timezone_id: str | None = None
    ready_for_netsuite: bool = False

    def missing_fields_list(self) -> list[str]:
        return _parse_json_list(self.missing_fields)

    def ambiguities_list(self) -> list[str]:
        return _parse_json_list(self.ambiguities)

    def to_dict(self) -> dict[str, Any]:
        return {
            "email_id": self.email_id,
            "model": self.model,
            "prompt_version": self.prompt_version,
            "summary": self.summary,
            "customer": self.customer,
            "customer_email": self.customer_email,
            "issue_description": self.issue_description,
            "tasks_already_performed": self.tasks_already_performed,
            "priority": self.priority,
            "technician_required": (
                1 if self.technician_required is True
                else (0 if self.technician_required is False else None)
            ),
            "location": self.location,
            "required_action": self.required_action,
            "category": self.category,
            "case_type": self.case_type,
            "contact_name": self.contact_name,
            "contact_phone": self.contact_phone,
            "requested_date": self.requested_date,
            "requested_time": self.requested_time,
            "confidence": self.confidence,
            "needs_human_review": 1 if self.needs_human_review else 0,
            "processing_status": self.processing_status,
            "error_message": self.error_message,
            "retry_count": self.retry_count,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "missing_fields": self.missing_fields,
            "ambiguities": self.ambiguities,
            "routing_notes": self.routing_notes,
            "suggested_priority_reason": self.suggested_priority_reason,
            "project_name_hint": self.project_name_hint,
            "customer_name_hint": self.customer_name_hint,
            "contact_name_hint": self.contact_name_hint,
            "ns_project_id": self.ns_project_id,
            "ns_customer_id": self.ns_customer_id,
            "ns_contact_id": self.ns_contact_id,
            "ns_priority_id": self.ns_priority_id,
            "ns_case_type_id": self.ns_case_type_id,
            "ns_category_id": self.ns_category_id,
            "ns_timezone_id": self.ns_timezone_id,
            "ready_for_netsuite": 1 if self.ready_for_netsuite else 0,
        }

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> AIAnalysis:
        tech = row.get("technician_required")
        if tech is None:
            technician_required = None
        else:
            technician_required = bool(int(tech))
        return cls(
            id=row.get("id"),
            email_id=row["email_id"],
            model=row.get("model"),
            prompt_version=row.get("prompt_version"),
            summary=row.get("summary"),
            customer=row.get("customer"),
            customer_email=row.get("customer_email"),
            issue_description=row.get("issue_description"),
            tasks_already_performed=row.get("tasks_already_performed"),
            priority=row.get("priority"),
            technician_required=technician_required,
            location=row.get("location"),
            required_action=row.get("required_action"),
            category=row.get("category"),
            case_type=row.get("case_type"),
            contact_name=row.get("contact_name"),
            contact_phone=row.get("contact_phone"),
            requested_date=row.get("requested_date"),
            requested_time=row.get("requested_time"),
            confidence=row.get("confidence"),
            needs_human_review=bool(int(row.get("needs_human_review", 0))),
            processing_status=row.get("processing_status", AI_STATUS_PENDING),
            error_message=row.get("error_message"),
            retry_count=int(row.get("retry_count", 0)),
            input_tokens=row.get("input_tokens"),
            output_tokens=row.get("output_tokens"),
            created_at=row.get("created_at", ""),
            updated_at=row.get("updated_at", ""),
            missing_fields=row.get("missing_fields"),
            ambiguities=row.get("ambiguities"),
            routing_notes=row.get("routing_notes"),
            suggested_priority_reason=row.get("suggested_priority_reason"),
            project_name_hint=row.get("project_name_hint"),
            customer_name_hint=row.get("customer_name_hint"),
            contact_name_hint=row.get("contact_name_hint"),
            ns_project_id=row.get("ns_project_id"),
            ns_customer_id=row.get("ns_customer_id"),
            ns_contact_id=row.get("ns_contact_id"),
            ns_priority_id=row.get("ns_priority_id"),
            ns_case_type_id=row.get("ns_case_type_id"),
            ns_category_id=row.get("ns_category_id"),
            ns_timezone_id=row.get("ns_timezone_id"),
            ready_for_netsuite=bool(int(row.get("ready_for_netsuite", 0) or 0)),
        )


@dataclass
class RawAIResponse:
    """Raw structured response from an AI provider before validation."""

    summary: Any = None
    customer: Any = None
    customer_email: Any = None
    issue_description: Any = None
    tasks_already_performed: Any = None
    priority: Any = None
    technician_required: Any = None
    location: Any = None
    required_action: Any = None
    category: Any = None
    case_type: Any = None
    contact_name: Any = None
    contact_phone: Any = None
    requested_date: Any = None
    requested_time: Any = None
    confidence: Any = None
    needs_human_review: Any = None
    missing_fields: Any = None
    ambiguities: Any = None
    routing_notes: Any = None
    suggested_priority_reason: Any = None
    project_name_hint: Any = None
    customer_name_hint: Any = None
    contact_name_hint: Any = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RawAIResponse:
        return cls(
            summary=data.get("summary"),
            customer=data.get("customer"),
            customer_email=data.get("customer_email"),
            issue_description=data.get("issue_description"),
            tasks_already_performed=data.get("tasks_already_performed"),
            priority=data.get("priority"),
            technician_required=data.get("technician_required"),
            location=data.get("location"),
            required_action=data.get("required_action"),
            category=data.get("category"),
            case_type=data.get("case_type"),
            contact_name=data.get("contact_name"),
            contact_phone=data.get("contact_phone"),
            requested_date=data.get("requested_date"),
            requested_time=data.get("requested_time"),
            confidence=data.get("confidence"),
            needs_human_review=data.get("needs_human_review"),
            missing_fields=data.get("missing_fields"),
            ambiguities=data.get("ambiguities"),
            routing_notes=data.get("routing_notes"),
            suggested_priority_reason=data.get("suggested_priority_reason"),
            project_name_hint=data.get("project_name_hint"),
            customer_name_hint=data.get("customer_name_hint"),
            contact_name_hint=data.get("contact_name_hint"),
        )
