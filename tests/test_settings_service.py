"""Tests for .env file updates and ingestion settings persistence."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.config.env_file import format_env_value, upsert_env_values
from app.config.settings import get_settings
from app.web.services.settings_service import SettingsService, SettingsValidationError


def test_upsert_env_preserves_comments(tmp_path: Path):
    env_path = tmp_path / ".env"
    env_path.write_text(
        "# keep me\nPOLLING_INTERVAL_SECONDS=60\nWEB_HOST=127.0.0.1\n",
        encoding="utf-8",
    )
    upsert_env_values(env_path, {"POLLING_INTERVAL_SECONDS": "15", "LOG_LEVEL": "DEBUG"})
    text = env_path.read_text(encoding="utf-8")
    assert "# keep me" in text
    assert "POLLING_INTERVAL_SECONDS=15" in text
    assert "WEB_HOST=127.0.0.1" in text
    assert "LOG_LEVEL=DEBUG" in text


def test_format_env_value_quotes_json_with_spaces():
    raw = '[{"mailbox":"","folder":"Plugout Support"},{"mailbox":"","folder":"Inbox"}]'
    formatted = format_env_value(raw)
    assert formatted.startswith('"')
    assert formatted.endswith('"')
    assert "Plugout Support" in formatted


def test_save_ingestion_settings_quotes_monitored_folders(tmp_path: Path, restore_ingestion_env):
    env_path = tmp_path / ".env"
    env_path.write_text("POLLING_INTERVAL_SECONDS=60\n", encoding="utf-8")
    service = SettingsService(env_path=env_path)
    service.save_ingestion_settings(
        {
            "monitored_folders": [
                {"mailbox": "", "folder": "Plugout Support"},
                {"mailbox": "", "folder": "Inbox"},
            ],
            "polling_interval_seconds": 45,
            "initial_sync_period": "30d",
            "sqlite_db_path": "data/test.db",
            "log_dir": "logs",
            "log_level": "WARNING",
        }
    )
    text = env_path.read_text(encoding="utf-8")
    assert 'MONITORED_FOLDERS="' in text
    assert "Plugout Support" in text


def test_save_ingestion_settings(tmp_path: Path, restore_ingestion_env):
    env_path = tmp_path / ".env"
    env_path.write_text("POLLING_INTERVAL_SECONDS=60\n", encoding="utf-8")
    service = SettingsService(env_path=env_path)
    settings = service.save_ingestion_settings(
        {
            "monitored_folders": [{"mailbox": "", "folder": "Inbox"}],
            "polling_interval_seconds": 45,
            "initial_sync_period": "30d",
            "sqlite_db_path": "data/test.db",
            "log_dir": "logs",
            "log_level": "WARNING",
        }
    )
    assert settings.polling_interval_seconds == 45
    assert settings.initial_sync_period == "30d"
    assert settings.log_level == "WARNING"
    text = env_path.read_text(encoding="utf-8")
    assert "POLLING_INTERVAL_SECONDS=45" in text
    assert "Inbox" in text


def test_save_ai_and_web_settings(tmp_path: Path, restore_ingestion_env):
    env_path = tmp_path / ".env"
    env_path.write_text("POLLING_INTERVAL_SECONDS=60\n", encoding="utf-8")
    service = SettingsService(env_path=env_path)
    settings = service.save_ingestion_settings(
        {
            "monitored_folders": [{"mailbox": "", "folder": "Inbox"}],
            "polling_interval_seconds": 45,
            "initial_sync_period": "30d",
            "sqlite_db_path": "data/test.db",
            "log_dir": "logs",
            "log_level": "WARNING",
            "web_page_size": 50,
            "web_refresh_interval_seconds": 0,
            "web_live_poll_seconds": 15,
            "email_undo_expires_seconds": 90,
            "email_confirm_delete": False,
            "email_selection_dock": True,
            "claude_model": "claude-haiku-4-5-20251001",
            "ai_max_tokens": 4096,
            "ai_auto_process": True,
            "max_ai_retries": 3,
            "ai_processing_interval": 45,
            "ai_confidence_threshold": 0.85,
            "allow_dev_tools": True,
        }
    )
    assert settings.ai_confidence_threshold == pytest.approx(0.85)
    assert settings.ai_max_tokens == 4096
    assert settings.web_page_size == 50
    assert settings.ai_auto_process is True
    assert settings.email_undo_expires_seconds == 90
    assert settings.email_confirm_delete is False
    assert settings.email_selection_dock is True
    text = env_path.read_text(encoding="utf-8")
    assert "AI_CONFIDENCE_THRESHOLD=0.85" in text
    assert "AI_MAX_TOKENS=4096" in text
    assert "WEB_PAGE_SIZE=50" in text
    assert "AI_AUTO_PROCESS=true" in text
    assert "ALLOW_DEV_TOOLS=true" in text
    assert "EMAIL_UNDO_EXPIRES_SECONDS=90" in text
    assert "EMAIL_CONFIRM_DELETE=false" in text
    assert "EMAIL_SELECTION_DOCK=true" in text
    # Avoid leaking tmp .env keys into later tests via os.environ / settings cache
    for key in (
        "EMAIL_UNDO_EXPIRES_SECONDS",
        "EMAIL_CONFIRM_DELETE",
        "EMAIL_SELECTION_DOCK",
    ):
        os.environ.pop(key, None)
    get_settings(reload=True)


def test_save_rejects_bad_confidence(tmp_path: Path):
    service = SettingsService(env_path=tmp_path / ".env")
    with pytest.raises(SettingsValidationError, match="ai_confidence_threshold"):
        service.save_ingestion_settings(
            {
                "monitored_folders": [{"mailbox": "", "folder": "Inbox"}],
                "polling_interval_seconds": 45,
                "initial_sync_period": "30d",
                "sqlite_db_path": "data/test.db",
                "log_dir": "logs",
                "log_level": "INFO",
                "ai_confidence_threshold": 1.5,
            }
        )


def test_save_rejects_empty_folders(tmp_path: Path):
    service = SettingsService(env_path=tmp_path / ".env")
    with pytest.raises(SettingsValidationError, match="folder"):
        service.save_ingestion_settings(
            {
                "monitored_folders": [],
                "polling_interval_seconds": 30,
                "initial_sync_period": "7d",
                "sqlite_db_path": "data/emails.db",
                "log_dir": "logs",
                "log_level": "INFO",
            }
        )


def test_save_rejects_unknown_claude_model(tmp_path: Path):
    service = SettingsService(env_path=tmp_path / ".env")
    with pytest.raises(SettingsValidationError, match="claude_model"):
        service.save_ingestion_settings(
            {
                "monitored_folders": [{"mailbox": "", "folder": "Inbox"}],
                "polling_interval_seconds": 45,
                "initial_sync_period": "30d",
                "sqlite_db_path": "data/test.db",
                "log_dir": "logs",
                "log_level": "INFO",
                "claude_model": "not-a-real-model",
            }
        )


def test_save_rejects_bad_sync_period(tmp_path: Path):
    service = SettingsService(env_path=tmp_path / ".env")
    with pytest.raises(SettingsValidationError, match="initial_sync_period"):
        service.save_ingestion_settings(
            {
                "monitored_folders": [{"mailbox": "", "folder": "Inbox"}],
                "polling_interval_seconds": 30,
                "initial_sync_period": "2d",
                "sqlite_db_path": "data/emails.db",
                "log_dir": "logs",
                "log_level": "INFO",
            }
        )


def test_display_path_relative():
    from app.config.settings import PROJECT_ROOT, Settings

    path = PROJECT_ROOT / "data" / "emails.db"
    assert Settings.display_path(path) == "data/emails.db"
