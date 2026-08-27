"""Tests for application settings."""

import os
from pathlib import Path

import pytest

from app.config.settings import Settings, MonitoredFolder


def test_parse_monitored_folders_valid():
    raw = '[{"mailbox":"a@b.com","folder":"Inbox"},{"mailbox":"","folder":"Sent Items"}]'
    folders = Settings._parse_monitored_folders(raw)
    assert len(folders) == 2
    assert folders[0] == MonitoredFolder(mailbox="a@b.com", folder="Inbox")
    assert folders[1].mailbox == ""


def test_parse_monitored_folders_invalid_json():
    with pytest.raises(ValueError, match="valid JSON"):
        Settings._parse_monitored_folders("not json")


def test_parse_monitored_folders_empty_list():
    with pytest.raises(ValueError, match="non-empty"):
        Settings._parse_monitored_folders("[]")


def test_get_sync_cutoff_periods():
    settings = Settings(initial_sync_period="7d")
    cutoff = settings.get_sync_cutoff()
    assert cutoff is not None

    settings = Settings(initial_sync_period="all")
    assert settings.get_sync_cutoff() is None


def test_from_env_with_custom_values(monkeypatch, tmp_path):
    monkeypatch.setenv("MONITORED_FOLDERS", '[{"mailbox":"","folder":"Inbox"}]')
    monkeypatch.setenv("POLLING_INTERVAL_SECONDS", "30")
    monkeypatch.setenv("INITIAL_SYNC_PERIOD", "30d")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "custom.db"))
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("WEB_HOST", "127.0.0.1")
    monkeypatch.setenv("WEB_PORT", "9000")
    monkeypatch.setenv("WEB_PAGE_SIZE", "50")
    monkeypatch.setenv("WEB_REFRESH_INTERVAL_SECONDS", "15")

    settings = Settings.from_env(env_file=Path("/nonexistent/.env"))
    assert settings.polling_interval_seconds == 30
    assert settings.initial_sync_period == "30d"
    assert settings.sqlite_db_path == tmp_path / "custom.db"
    assert settings.log_level == "DEBUG"
    assert settings.web_host == "127.0.0.1"
    assert settings.web_port == 9000
    assert settings.web_page_size == 50
    assert settings.web_refresh_interval_seconds == 15


def test_from_env_overrides_stale_environment(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text(
        'MONITORED_FOLDERS=[{"mailbox":"","folder":"Plugout Support"}]\n'
        "POLLING_INTERVAL_SECONDS=45\n"
        "INITIAL_SYNC_PERIOD=7d\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("MONITORED_FOLDERS", '[{"mailbox":"","folder":"Inbox"}]')
    monkeypatch.setenv("POLLING_INTERVAL_SECONDS", "30")

    settings = Settings.from_env(env_file=env_path)
    assert len(settings.monitored_folders) == 1
    assert settings.monitored_folders[0].folder == "Plugout Support"
    assert settings.polling_interval_seconds == 45
