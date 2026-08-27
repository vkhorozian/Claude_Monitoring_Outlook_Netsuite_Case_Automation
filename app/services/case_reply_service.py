"""Send NetSuite case number notification after case create.

TESTING: original Outlook thread reply is disabled. Notifications go to
CASE_NOTIFY_EMAIL (see .env) until thread reply is re-enabled.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

from app.config.settings import Settings
from app.database.connection import DatabaseConnection
from app.database.ops_repository import OpsRepository
from app.database.repository import AIAnalysisRepository, EmailRepository
from app.email.outlook_send import send_simple_email

# from app.email.outlook_send import reply_to_entry  # restore when enabling thread reply

logger = logging.getLogger(__name__)

# TESTING ONLY — set CASE_NOTIFY_EMAIL in .env; restore thread reply when ready
TESTING_CASE_NOTIFY_EMAIL = (
    os.getenv("CASE_NOTIFY_EMAIL", "you@example.com").strip() or "you@example.com"
)


def _line(label: str, value: object | None) -> str:
    text = "(none)" if value is None or value == "" else str(value)
    return f"{label}: {text}"


def _build_test_notify_body(
    *,
    case_number: str,
    email,
    analysis,
    link: dict,
) -> str:
    """Rich testing body so you can see what was created / extracted."""
    payload_raw = link.get("request_payload_redacted")
    payload_pretty = "(none)"
    if payload_raw:
        try:
            parsed = json.loads(payload_raw) if isinstance(payload_raw, str) else payload_raw
            payload_pretty = json.dumps(parsed, indent=2)
        except (TypeError, json.JSONDecodeError):
            payload_pretty = str(payload_raw)

    missing = analysis.missing_fields_list() if analysis else []
    ambiguities = analysis.ambiguities_list() if analysis else []

    lines = [
        "TESTING: case notification (original customer thread reply is DISABLED).",
        "This message was sent only to the internal test address.",
        "",
        "=== NETSUITE CASE ===",
        _line("Case number", case_number),
        _line("Internal ID", link.get("netsuite_internal_id")),
        _line("Link status", link.get("status")),
        _line("Reply status", link.get("reply_status")),
        "",
        "=== SOURCE EMAIL ===",
        _line("Email id", getattr(email, "email_id", None)),
        _line("Subject", getattr(email, "subject", None)),
        _line("From", getattr(email, "sender_email", None) or getattr(email, "sender_name", None)),
        _line("Mailbox", getattr(email, "mailbox", None)),
        _line("Folder", getattr(email, "folder", None)),
        _line("Received", getattr(email, "received_time", None)),
        _line("Conversation id", getattr(email, "conversation_id", None)),
        "",
        "=== AI EXTRACTION (what Claude produced) ===",
    ]
    if analysis is None:
        lines.append("(no AI analysis record found)")
    else:
        lines.extend(
            [
                _line("Status", analysis.processing_status),
                _line("Confidence", analysis.confidence),
                _line("Needs human review", analysis.needs_human_review),
                _line("Model", analysis.model),
                _line("Prompt version", analysis.prompt_version),
                _line("Summary", analysis.summary),
                _line("Customer", analysis.customer),
                _line("Customer email", analysis.customer_email),
                _line("Issue", analysis.issue_description),
                _line("Priority", analysis.priority),
                _line("Priority reason", analysis.suggested_priority_reason),
                _line("Category", analysis.category),
                _line("Case type", analysis.case_type),
                _line("Location", analysis.location),
                _line("Required action", analysis.required_action),
                _line("Routing notes", analysis.routing_notes),
                _line("Contact name", analysis.contact_name),
                _line("Contact phone", analysis.contact_phone),
                _line("Requested date", analysis.requested_date),
                _line("Requested time", analysis.requested_time),
                _line("Project hint", analysis.project_name_hint),
                _line("Customer hint", analysis.customer_name_hint),
                _line("Contact hint", analysis.contact_name_hint),
                _line("Missing fields", ", ".join(missing) if missing else "(none)"),
                _line("Ambiguities", "; ".join(ambiguities) if ambiguities else "(none)"),
                "",
                "=== NETSUITE IDS BOUND ON ANALYSIS ===",
                _line("Project ID", analysis.ns_project_id),
                _line("Customer ID", analysis.ns_customer_id),
                _line("Contact ID", analysis.ns_contact_id),
                _line("Priority ID", analysis.ns_priority_id),
                _line("Case type ID", analysis.ns_case_type_id),
                _line("Category ID", analysis.ns_category_id),
                _line("Timezone ID", analysis.ns_timezone_id),
                _line("Ready for NetSuite", analysis.ready_for_netsuite),
            ]
        )

    lines.extend(
        [
            "",
            "=== PAYLOAD SENT TO NETSUITE (redacted) ===",
            payload_pretty,
            "",
            "End of test notification.",
        ]
    )
    return "\n".join(lines)


def send_case_number_reply(settings: Settings, email_id: str) -> dict:
    db = DatabaseConnection(settings.sqlite_db_path)
    db.connect()
    ops = OpsRepository(db)
    email_repo = EmailRepository(db)
    analysis_repo = AIAnalysisRepository(db)

    link = ops.get_case_link(email_id)
    if not link:
        raise ValueError("No NetSuite case link for this email")
    if link.get("reply_status") == "sent":
        logger.info("Reply already sent for email %s", email_id[:12])
        return link

    case_number = link.get("netsuite_case_number")
    if not case_number:
        raise ValueError("Case number missing; cannot reply")

    email = email_repo.get_by_id(email_id)
    if email is None:
        raise ValueError("Email record not found")

    analysis = analysis_repo.get_latest_for_email(email_id)

    # --- Original-thread reply (DISABLED for testing) -----------------------
    # if not email.entry_id:
    #     raise ValueError("Original Outlook EntryID not available for reply")
    # reply_to_entry(email.entry_id, body, store_id=email.store_id)
    # -----------------------------------------------------------------------

    reply_key = f"reply-test:{email_id}:{case_number}"
    if link.get("reply_idempotency_key") == reply_key and link.get("reply_status") == "sent":
        return link

    subject = f"[TEST] NetSuite case {case_number} — {email.subject or '(no subject)'}"
    body = _build_test_notify_body(
        case_number=case_number,
        email=email,
        analysis=analysis,
        link=link,
    )
    try:
        send_simple_email(TESTING_CASE_NOTIFY_EMAIL, subject, body)
        now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        ops.update_case_link(
            int(link["id"]),
            reply_status="sent",
            reply_idempotency_key=reply_key,
            reply_sent_at=now,
            reply_error=None,
        )
        ops.insert_ns_op(
            {
                "operation": "case_reply",
                "source": "bridge",
                "email_id": email_id,
                "success": 1,
                "request_summary": {
                    "caseNumber": case_number,
                    "mode": "testing_hardcoded_email",
                    "to": TESTING_CASE_NOTIFY_EMAIL,
                },
                "response_summary": {"reply_status": "sent"},
            }
        )
        logger.info(
            "TEST case notify sent to %s for case %s",
            TESTING_CASE_NOTIFY_EMAIL,
            case_number,
        )
    except Exception as exc:
        ops.update_case_link(
            int(link["id"]),
            reply_status="failed",
            reply_error=str(exc)[:1000],
        )
        ops.insert_ns_op(
            {
                "operation": "case_reply",
                "source": "bridge",
                "email_id": email_id,
                "success": 0,
                "error_message": str(exc)[:1000],
            }
        )
        raise

    return ops.get_case_link(email_id) or link
