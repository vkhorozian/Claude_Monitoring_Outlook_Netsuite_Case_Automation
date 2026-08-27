"""Idempotent NetSuite case creation bridged from AI analysis."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from app.config.settings import Settings
from app.database.connection import DatabaseConnection
from app.database.ops_repository import OpsRepository
from app.database.repository import AIAnalysisRepository, EmailRepository
from app.netsuite.cases import CaseService
from app.netsuite.connection import NetSuiteConnection, NetSuiteCredentials, NetSuiteError
from app.netsuite.lookups import LookupsService

logger = logging.getLogger(__name__)


def _redact_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Keep IDs/titles only — never secrets."""
    safe = {}
    for key, value in payload.items():
        if key.lower() in {"consumer_secret", "token_secret", "password", "authorization"}:
            continue
        safe[key] = value
    return safe


def build_netsuite_client(settings: Settings) -> tuple[NetSuiteConnection, CaseService, LookupsService]:
    if not settings.netsuite_configured:
        raise NetSuiteError("NetSuite credentials are not configured")
    creds = NetSuiteCredentials(
        account_id=settings.netsuite_account_id,
        consumer_key=settings.netsuite_consumer_key,
        consumer_secret=settings.netsuite_consumer_secret,
        token_id=settings.netsuite_token_id,
        token_secret=settings.netsuite_token_secret,
    )
    conn = NetSuiteConnection(creds)
    return conn, CaseService(conn), LookupsService(conn)


def try_auto_create_case(settings: Settings, email_id: str) -> dict[str, Any] | None:
    """Create a case only when analysis is ready_for_netsuite with required IDs."""
    db = DatabaseConnection(settings.sqlite_db_path)
    db.connect()
    analysis_repo = AIAnalysisRepository(db)
    analysis = analysis_repo.get_latest_for_email(email_id)
    if analysis is None:
        return None
    if not analysis.ready_for_netsuite or not analysis.ns_project_id:
        logger.info(
            "Skip auto NetSuite create for %s — not ready (ready=%s project=%s)",
            email_id[:12],
            analysis.ready_for_netsuite,
            analysis.ns_project_id,
        )
        return None
    return create_case_for_email(settings, email_id, source="worker")


def create_case_for_email(
    settings: Settings,
    email_id: str,
    *,
    source: str = "bridge",
) -> dict[str, Any]:
    """
    Create (or return existing) NetSuite case for an email.

    Idempotent via email_netsuite_cases.idempotency_key = email_id.
    """
    db = DatabaseConnection(settings.sqlite_db_path)
    db.connect()
    email_repo = EmailRepository(db)
    analysis_repo = AIAnalysisRepository(db)
    ops = OpsRepository(db)

    email = email_repo.get_by_id(email_id)
    if email is None:
        raise ValueError("Email not found")

    analysis = analysis_repo.get_latest_for_email(email_id)
    if analysis is None:
        raise ValueError("No AI analysis found for this email")

    idempotency_key = email_id
    existing = ops.get_case_by_idempotency(idempotency_key)
    if existing and existing.get("status") == "created" and existing.get("netsuite_case_number"):
        logger.info(
            "Idempotent hit: case %s already linked to email %s",
            existing.get("netsuite_case_number"),
            email_id[:12],
        )
        return existing
    if existing and existing.get("status") == "creating":
        raise ValueError("Case creation already in progress for this email")

    project_id = analysis.ns_project_id
    if not project_id:
        link_id = ops.upsert_case_link(
            {
                "email_id": email_id,
                "conversation_id": email.conversation_id,
                "entry_id": email.entry_id,
                "internet_message_id": email.internet_message_id,
                "status": "skipped",
                "idempotency_key": idempotency_key,
                "last_error": "Missing ns_project_id — use Resolve page",
            }
        )
        raise ValueError("NetSuite project ID is required. Open Resolve to select a project.")

    title = (analysis.summary or email.subject or "Service request")[:200]
    payload: dict[str, Any] = {
        "title": title,
        "projectId": project_id,
        "details": analysis.issue_description or analysis.summary or "",
        "email": analysis.customer_email or email.sender_email or "",
    }
    if analysis.ns_customer_id:
        payload["customerId"] = analysis.ns_customer_id
    if analysis.ns_contact_id:
        payload["contactId"] = analysis.ns_contact_id
    if analysis.ns_case_type_id:
        payload["caseTypeId"] = analysis.ns_case_type_id
    elif analysis.case_type:
        payload["caseTypeHint"] = analysis.case_type
    if analysis.ns_category_id:
        payload["categoryId"] = analysis.ns_category_id
    elif analysis.category:
        payload["categoryHint"] = analysis.category
    if analysis.ns_priority_id:
        payload["priorityId"] = analysis.ns_priority_id
    elif analysis.priority:
        payload["priorityHint"] = analysis.priority
    if analysis.ns_timezone_id:
        payload["timeZoneId"] = analysis.ns_timezone_id
    if analysis.requested_date:
        payload["startDate"] = analysis.requested_date
    if analysis.requested_time:
        payload["startTime"] = analysis.requested_time

    link_id = ops.upsert_case_link(
        {
            "email_id": email_id,
            "conversation_id": email.conversation_id,
            "entry_id": email.entry_id,
            "internet_message_id": email.internet_message_id,
            "status": "creating",
            "idempotency_key": idempotency_key,
            "request_payload_redacted": _redact_payload(payload),
            "last_error": None,
        }
    )

    started = time.perf_counter()
    try:
        _conn, cases, lookups = build_netsuite_client(settings)
        if not payload.get("customerId") and project_id:
            try:
                project = lookups.get_project(str(project_id))
                customer_id = project.get("customerId")
                if customer_id:
                    payload["customerId"] = str(customer_id)
            except NetSuiteError:
                logger.warning("Could not resolve customer from project %s", project_id)
        if not payload.get("contactId") and payload.get("customerId") and analysis.contact_name_hint:
            try:
                contacts = lookups.search_contacts(
                    customer_id=str(payload["customerId"]),
                    q=analysis.contact_name_hint,
                    limit=5,
                )
                items = contacts.get("items") or []
                if len(items) == 1 and items[0].get("id"):
                    payload["contactId"] = str(items[0]["id"])
            except (NetSuiteError, ValueError):
                logger.debug("Contact auto-match skipped for email %s", email_id[:12])
        created = cases.create(payload)
        duration_ms = int((time.perf_counter() - started) * 1000)
        ops.update_case_link(
            link_id,
            status="created",
            netsuite_internal_id=str(created.get("id") or ""),
            netsuite_case_number=str(created.get("caseNumber") or ""),
            last_error=None,
            request_payload_redacted=_redact_payload(payload),
        )
        ops.insert_ns_op(
            {
                "operation": "case_create",
                "source": source,
                "email_id": email_id,
                "success": 1,
                "duration_ms": duration_ms,
                "request_summary": _redact_payload(payload),
                "response_summary": {
                    "id": created.get("id"),
                    "caseNumber": created.get("caseNumber"),
                    "title": created.get("title"),
                },
            }
        )
        link = ops.get_case_link(email_id)
        # Attempt thread reply (idempotent)
        try:
            from app.services.case_reply_service import send_case_number_reply

            send_case_number_reply(settings, email_id)
            link = ops.get_case_link(email_id)
        except Exception as reply_exc:
            logger.warning("Case created but reply failed: %s", reply_exc)
        return link or created
    except Exception as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        err = str(exc)
        status_code = getattr(exc, "status_code", None)
        ops.update_case_link(link_id, status="failed", last_error=err[:1000])
        ops.insert_ns_op(
            {
                "operation": "case_create",
                "source": source,
                "email_id": email_id,
                "success": 0,
                "http_status": status_code,
                "duration_ms": duration_ms,
                "request_summary": _redact_payload(payload),
                "error_message": err[:1000],
            }
        )
        raise


def resolve_and_save_ids(
    settings: Settings,
    email_id: str,
    *,
    ns_project_id: str | None = None,
    ns_customer_id: str | None = None,
    ns_contact_id: str | None = None,
    ns_priority_id: str | None = None,
    ns_case_type_id: str | None = None,
    ns_category_id: str | None = None,
    ns_timezone_id: str | None = None,
    field_updates: dict[str, Any] | None = None,
    mark_ready: bool = False,
    create_case: bool = False,
) -> dict[str, Any]:
    """Persist human-resolved NetSuite IDs onto the latest analysis."""
    db = DatabaseConnection(settings.sqlite_db_path)
    db.connect()
    analysis_repo = AIAnalysisRepository(db)
    analysis = analysis_repo.get_latest_for_email(email_id)
    if analysis is None or analysis.id is None:
        raise ValueError("No AI analysis found")

    data: dict[str, Any] = {}
    if field_updates:
        data.update(field_updates)
    if ns_project_id is not None:
        data["ns_project_id"] = ns_project_id or None
    if ns_customer_id is not None:
        data["ns_customer_id"] = ns_customer_id or None
    if ns_contact_id is not None:
        data["ns_contact_id"] = ns_contact_id or None
    if ns_priority_id is not None:
        data["ns_priority_id"] = ns_priority_id or None
    if ns_case_type_id is not None:
        data["ns_case_type_id"] = ns_case_type_id or None
    if ns_category_id is not None:
        data["ns_category_id"] = ns_category_id or None
    if ns_timezone_id is not None:
        data["ns_timezone_id"] = ns_timezone_id or None

    project = data.get("ns_project_id", analysis.ns_project_id)
    ready = bool(mark_ready and project)
    data["ready_for_netsuite"] = 1 if ready else 0
    if ready:
        data["needs_human_review"] = 0
        data["processing_status"] = "completed"
        data["missing_fields"] = json.dumps([])

    analysis_repo.save_result(analysis.id, data)
    result: dict[str, Any] = {"analysis_id": analysis.id, "ready_for_netsuite": ready}
    if create_case and ready:
        result["case"] = create_case_for_email(settings, email_id, source="resolve")
    return result
