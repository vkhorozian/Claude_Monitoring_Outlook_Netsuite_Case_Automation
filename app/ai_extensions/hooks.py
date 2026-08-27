"""Thin hooks — the only integration surface used by the core AI worker."""

from __future__ import annotations

import json
import logging

from app.ai_extensions.artifacts import (
    append_case_file,
    append_learning_candidates,
    extract_extension_payload,
)
from app.ai_extensions.config import ExtensionsConfig
from app.ai_extensions.prompt_builder import build_augmented_system_prompt
from app.ai_extensions.validator import parse_extension_response
from app.config.settings import Settings
from app.email.models import NormalizedEmail

logger = logging.getLogger(__name__)


def prepare_system_prompt(settings: Settings, base_system_prompt: str) -> str:
    """Return base prompt, or an augmented prompt when extensions are enabled."""
    config = ExtensionsConfig.from_settings(settings)
    if not config.enabled:
        return base_system_prompt
    return build_augmented_system_prompt(base_system_prompt, config)


def on_analysis_complete(
    settings: Settings,
    email: NormalizedEmail,
    analysis_id: int,
    raw_response_text: str,
    summary: str | None,
) -> None:
    """Write case file + learning candidates after a successful core validation."""
    config = ExtensionsConfig.from_settings(settings)
    if not config.enabled:
        return

    try:
        data = json.loads(raw_response_text.strip())
    except json.JSONDecodeError:
        logger.warning("Extensions: could not parse response JSON for artifacts")
        return

    if not isinstance(data, dict):
        return

    ticket, candidates = extract_extension_payload(data)
    parsed = parse_extension_response(data)

    if parsed.ticket:
        ticket = parsed.ticket
    if parsed.learning_candidates:
        candidates = parsed.learning_candidates

    try:
        append_case_file(config, email, analysis_id, ticket, summary)
        append_learning_candidates(config, email, analysis_id, candidates)
    except OSError as exc:
        logger.error("Extensions artifact write failed: %s", exc)
