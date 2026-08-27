"""Tests for Claude provider response parsing."""

from __future__ import annotations

from types import SimpleNamespace

from app.ai.provider import ClaudeProvider


def _block(block_type: str, **kwargs):
    return SimpleNamespace(type=block_type, **kwargs)


def test_extract_response_text_single_text_block():
    message = SimpleNamespace(
        content=[_block("text", text='{"summary": "ok"}')],
    )
    assert ClaudeProvider._extract_response_text(message) == '{"summary": "ok"}'


def test_extract_response_text_skips_thinking_block():
    message = SimpleNamespace(
        content=[
            _block("thinking", thinking="Let me analyze this email..."),
            _block("text", text='{"summary": "Camera offline"}'),
        ],
    )
    assert ClaudeProvider._extract_response_text(message) == '{"summary": "Camera offline"}'


def test_extract_response_text_joins_multiple_text_blocks():
    message = SimpleNamespace(
        content=[
            _block("text", text='{"summary": "Part 1"'),
            _block("text", text=' "priority": "high"}'),
        ],
    )
    assert "Part 1" in ClaudeProvider._extract_response_text(message)


def test_extract_response_text_empty_when_only_thinking():
    message = SimpleNamespace(
        content=[_block("thinking", thinking="internal reasoning")],
    )
    assert ClaudeProvider._extract_response_text(message) == ""
