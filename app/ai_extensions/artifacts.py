"""Write case files and learning candidate artifacts."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from app.ai_extensions.config import ExtensionsConfig
from app.email.models import NormalizedEmail

logger = logging.getLogger(__name__)


def _safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^\w\-]+", "_", value.strip())
    return cleaned[:120] or "unknown"


def case_key_for_email(email: NormalizedEmail) -> str:
    if email.conversation_id:
        return _safe_filename(email.conversation_id)
    return _safe_filename(email.email_id)


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _format_bullet_section(title: str, items: list[str]) -> str:
    if not items:
        return f"{title}:\n  (none)\n"
    lines = "\n".join(f"  - {item}" for item in items)
    return f"{title}:\n{lines}\n"


def append_case_file(
    config: ExtensionsConfig,
    email: NormalizedEmail,
    analysis_id: int,
    ticket: dict[str, Any] | None,
    summary: str | None,
) -> Path | None:
    """Append a ticket narrative section to the thread case file."""
    if not ticket and not summary:
        return None

    config.case_files_dir.mkdir(parents=True, exist_ok=True)
    case_path = config.case_files_dir / f"{case_key_for_email(email)}.txt"

    wrong = _string_list(ticket.get("what_is_wrong") if ticket else None)
    done = _string_list(ticket.get("what_has_been_done") if ticket else None)
    planned = _string_list(ticket.get("what_will_be_done") if ticket else None)
    questions = _string_list(ticket.get("open_questions") if ticket else None)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    subject = email.subject or "(no subject)"
    sender = email.sender_email or email.sender_name or "(unknown sender)"

    block = [
        "=" * 72,
        f"ENTRY  analysis_id={analysis_id}  email_id={email.email_id}",
        f"TIME   {timestamp}",
        f"FROM   {sender}",
        f"SUBJ   {subject}",
        "",
    ]
    if summary:
        block.append(f"SUMMARY:\n  {summary}\n")
    block.append(_format_bullet_section("WHAT IS WRONG", wrong))
    block.append(_format_bullet_section("WHAT HAS BEEN DONE", done))
    block.append(_format_bullet_section("WHAT WILL BE DONE", planned))
    block.append(_format_bullet_section("OPEN QUESTIONS", questions))
    block.append("")

    with case_path.open("a", encoding="utf-8") as handle:
        if not case_path.exists() or case_path.stat().st_size == 0:
            handle.write(f"CASE FILE  key={case_key_for_email(email)}\n\n")
        handle.write("\n".join(block))

    logger.info("Wrote case file entry: %s", case_path)
    return case_path


def append_learning_candidates(
    config: ExtensionsConfig,
    email: NormalizedEmail,
    analysis_id: int,
    candidates: list[str],
) -> None:
    """Append learning candidate rules to jsonl for human review."""
    if not candidates:
        return

    config.memory_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "email_id": email.email_id,
        "analysis_id": analysis_id,
        "conversation_id": email.conversation_id,
        "subject": email.subject,
        "candidates": candidates,
    }
    with config.candidates_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    logger.info(
        "Appended %d learning candidate(s) for analysis_id=%d",
        len(candidates),
        analysis_id,
    )


def extract_extension_payload(raw_json: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """Pull ticket + learning fields from a parsed AI response."""
    ticket = raw_json.get("ticket")
    if ticket is not None and not isinstance(ticket, dict):
        ticket = None
    candidates = _string_list(raw_json.get("learning_candidates"))
    return ticket, candidates[:3]
