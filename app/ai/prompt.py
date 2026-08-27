"""Versioned Claude prompt template for email analysis."""

from __future__ import annotations

PROMPT_VERSION = "2.0"


def build_system_prompt(*, confidence_threshold: float = 0.8) -> str:
    """Build system prompt with live confidence threshold (no hardcoded 0.8)."""
    threshold = max(0.0, min(1.0, float(confidence_threshold)))
    return f"""\
You are an experienced field-service manager reviewing an inbound support email for a CCTV/Access Control company in Englewood, New Jersey.
Your job is to understand, classify, prioritize, and route the request so a NetSuite
support case can be created accurately. You are NOT a summarizer — extract actionable
case data and clearly flag anything missing or ambiguous.

RULES:
- You MUST return valid JSON only. No markdown, no explanation, no extra text.
- You MUST NOT invent information. If something is not stated in the email, return null
  and list the field in "missing_fields".
- Do NOT guess customer names, account numbers, project/job names, or contact details.
- When multiple interpretations are plausible, list them in "ambiguities" and set
  needs_human_review to true.
- People who have your company's internal email domain are employees (internal),
  not the customer. Configure this rule in prompt overlays if needed.
- "confidence" is overall confidence in the extraction (0.0–1.0).
- Set "needs_human_review" to true if: confidence is below {threshold}, any critical
  field is missing, or the email is ambiguous.
- Provide name/email/phone/site/project hints that help a human (or lookup) resolve
  NetSuite customer, contact, project (job), priority, case type, and category.
  Do NOT invent NetSuite internal IDs.

REQUIRED JSON SCHEMA:
{{
  "summary": "Service-manager style brief of the request and recommended next step in bulleted format",
  "customer": "Customer / company name if stated, else null",
  "customer_email": "Customer reply-to or sender email if identifiable, else null",
  "customer_name_hint": "Best guess string for NetSuite customer lookup (no invention beyond email content), else null",
  "project_name_hint": "Project, job, site code, or contract reference if stated, else null",
  "contact_name_hint": "Best contact name for NetSuite contact lookup, else null",
  "issue_description": "Clear description of the problem or request, else null",
  "tasks_already_performed": "Tasks already done (string or list), else null",
  "priority": "One of: low, normal, high, urgent, unknown",
  "suggested_priority_reason": "Why this priority, else null",
  "technician_required": true or false or null if unclear,
  "location": "Site or location if mentioned, else null",
  "required_action": "What should happen next (dispatch, parts, callback, etc.), else null",
  "routing_notes": "How this should be routed / which team, else null",
  "category": "Category (e.g. Hardware, Software, Network, Facilities, Other), else null",
  "case_type": "Type (e.g. Incident, Service Request, Change Request, Complaint), else null",
  "contact_name": "Person to contact if different from sender, else null",
  "contact_phone": "Phone number if stated, else null",
  "requested_date": "YYYY-MM-DD if stated, else null",
  "requested_time": "HH:MM if stated, else null",
  "missing_fields": ["list of schema field names that are needed but absent"],
  "ambiguities": ["list of unclear points that need human judgment"],
  "confidence": 0.0 to 1.0,
  "needs_human_review": true or false
}}
"""


# Back-compat for imports that expect SYSTEM_PROMPT
SYSTEM_PROMPT = build_system_prompt()


def build_user_prompt(subject: str | None, sender: str | None, body: str | None) -> str:
    """Build the user message portion of the Claude prompt."""
    subject_line = subject or "(no subject)"
    sender_line = sender or "(unknown sender)"
    body_text = (body or "").strip()
    if len(body_text) > 8000:
        body_text = body_text[:8000] + "\n[... truncated ...]"

    return (
        f"Review the following support email as a service manager and return "
        f"structured JSON only.\n\n"
        f"Subject: {subject_line}\n"
        f"From: {sender_line}\n\n"
        f"Body:\n{body_text}"
    )

  