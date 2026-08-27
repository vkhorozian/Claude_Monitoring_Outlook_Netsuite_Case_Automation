"""Tests for optional AI extensions module."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.ai_extensions.artifacts import append_case_file, append_learning_candidates, case_key_for_email
from app.ai_extensions.config import ExtensionsConfig
from app.ai_extensions.hooks import on_analysis_complete, prepare_system_prompt
from app.ai_extensions.prompt_builder import build_augmented_system_prompt, load_approved_memory
from app.ai_extensions.validator import parse_extension_response
from app.ai.prompt import SYSTEM_PROMPT
from app.config.settings import Settings
from app.email.models import NormalizedEmail


def _email(**overrides) -> NormalizedEmail:
    base = dict(
        email_id="email-1",
        conversation_id="conv-abc",
        mailbox="user@example.com",
        folder="Inbox",
        sender_name="Jane",
        sender_email="jane@example.com",
        recipient=None,
        cc=None,
        subject="Camera offline",
        received_time="2026-08-19T12:00:00+00:00",
        body_text="Camera 24 is offline.",
        body_html=None,
        has_attachments=False,
        attachment_count=0,
        attachment_names="[]",
        is_read=False,
        importance="normal",
        created_at="2026-08-19T12:00:00+00:00",
        processed_at="2026-08-19T12:00:00+00:00",
        processing_status="success",
        entry_id=None,
        store_id=None,
        internet_message_id=None,
        error_message=None,
    )
    base.update(overrides)
    return NormalizedEmail(**base)


@pytest.fixture
def ext_config(tmp_path: Path, monkeypatch) -> ExtensionsConfig:
    data_dir = tmp_path / "ai-ext"
    monkeypatch.setenv("AI_EXTENSIONS_ENABLED", "true")
    monkeypatch.setenv("AI_EXTENSIONS_DIR", str(data_dir))
    settings = Settings()
    return ExtensionsConfig.from_settings(settings)


def test_prepare_system_prompt_disabled_by_default():
    settings = Settings()
    assert prepare_system_prompt(settings, SYSTEM_PROMPT) == SYSTEM_PROMPT


def test_build_augmented_system_prompt_includes_overlay_and_memory(ext_config, tmp_path):
    ext_config.approved_memory_path.parent.mkdir(parents=True, exist_ok=True)
    ext_config.approved_memory_path.write_text(
        "# comment\nWhen camera is offline, priority is often high.\n",
        encoding="utf-8",
    )
    augmented = build_augmented_system_prompt("BASE", ext_config)
    assert "BASE" in augmented
    assert "ADDITIONAL TASKS" in augmented
    assert "ADDITIONAL JSON FIELDS" in augmented
    assert "camera is offline" in augmented


def test_parse_extension_response():
    data = {
        "ticket": {
            "what_is_wrong": ["Camera down"],
            "what_has_been_done": [],
            "what_will_be_done": ["Dispatch tech"],
            "open_questions": ["Which site?"],
        },
        "learning_candidates": ["Rule one", "Rule two"],
    }
    parsed = parse_extension_response(data)
    assert parsed.ticket["what_is_wrong"] == ["Camera down"]
    assert parsed.learning_candidates == ["Rule one", "Rule two"]


def test_append_case_file_and_candidates(ext_config):
    email = _email()
    ticket = {
        "what_is_wrong": ["Camera 24 offline"],
        "what_has_been_done": [],
        "what_will_be_done": ["Send technician"],
        "open_questions": [],
    }
    case_path = append_case_file(ext_config, email, 7, ticket, "Summary line")
    assert case_path is not None
    text = case_path.read_text(encoding="utf-8")
    assert "CASE FILE" in text
    assert "Camera 24 offline" in text
    assert "Send technician" in text

    append_learning_candidates(ext_config, email, 7, ["Treat Genetec as VMS issues."])
    lines = ext_config.candidates_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["analysis_id"] == 7
    assert record["candidates"][0].startswith("Treat Genetec")


def test_on_analysis_complete_writes_artifacts(ext_config, monkeypatch):
    monkeypatch.setenv("AI_EXTENSIONS_ENABLED", "true")
    settings = Settings()
    email = _email()
    raw = json.dumps(
        {
            **{
                "summary": "s",
                "issue_description": "i",
                "priority": "high",
                "confidence": 0.9,
                "needs_human_review": False,
            },
            "ticket": {
                "what_is_wrong": ["Issue"],
                "what_has_been_done": [],
                "what_will_be_done": [],
                "open_questions": [],
            },
            "learning_candidates": ["New rule"],
        }
    )
    on_analysis_complete(settings, email, 3, raw, "Summary")
    assert list(ext_config.case_files_dir.glob("*.txt"))
    assert ext_config.candidates_path.exists()


def test_case_key_falls_back_to_email_id():
    email = _email(conversation_id=None, email_id="only-email-id")
    assert case_key_for_email(email) == "only-email-id"


def test_load_approved_memory_skips_comments(ext_config):
    ext_config.approved_memory_path.parent.mkdir(parents=True, exist_ok=True)
    ext_config.approved_memory_path.write_text("# skip\n\nValid rule here\n", encoding="utf-8")
    memory = load_approved_memory(ext_config)
    assert "Valid rule here" in memory
    assert "skip" not in memory
