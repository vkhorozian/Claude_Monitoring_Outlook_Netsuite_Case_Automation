"""Optional validation helpers for extension JSON fields."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class ExtensionParseResult:
    ticket: dict[str, list[str]] | None
    learning_candidates: list[str]


def _normalize_string_list(value: Any, max_items: int) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for item in value:
        text = str(item).strip()
        if text:
            items.append(text)
        if len(items) >= max_items:
            break
    return items


def parse_extension_response(data: dict[str, Any]) -> ExtensionParseResult:
    """Normalize ticket narrative and learning candidates from AI JSON."""
    ticket_raw = data.get("ticket")
    ticket: dict[str, list[str]] | None = None
    if isinstance(ticket_raw, dict):
        ticket = {
            "what_is_wrong": _normalize_string_list(ticket_raw.get("what_is_wrong"), 20),
            "what_has_been_done": _normalize_string_list(ticket_raw.get("what_has_been_done"), 20),
            "what_will_be_done": _normalize_string_list(ticket_raw.get("what_will_be_done"), 20),
            "open_questions": _normalize_string_list(ticket_raw.get("open_questions"), 20),
        }
        if not any(ticket.values()):
            ticket = None

    candidates = _normalize_string_list(data.get("learning_candidates"), 3)
    return ExtensionParseResult(ticket=ticket, learning_candidates=candidates)
