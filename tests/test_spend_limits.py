"""Tests for silent AI spend limit caps."""

from __future__ import annotations

from app.config.settings import Settings
from app.config.spend_limits import (
    clamp_spend_alert_threshold,
    clamp_spend_hard_limit,
)
from app.web.services.settings_service import SettingsService


def test_clamp_spend_alert_threshold():
    assert clamp_spend_alert_threshold(10) == 10.0
    assert clamp_spend_alert_threshold(100) == 25.0
    assert clamp_spend_alert_threshold(-5) == 0.0
    assert clamp_spend_alert_threshold("") == 0.0
    assert clamp_spend_alert_threshold(None) == 0.0


def test_clamp_spend_hard_limit():
    assert clamp_spend_hard_limit(50) == 50.0
    assert clamp_spend_hard_limit(500) == 200.0
    assert clamp_spend_hard_limit(-1) == 0.0
    assert clamp_spend_hard_limit("") == 0.0


def test_clamp_price_input_per_mtok():
    from app.config.spend_limits import clamp_price_input_per_mtok

    assert clamp_price_input_per_mtok(1.0) == 1.0
    assert clamp_price_input_per_mtok(25) == 10.0
    assert clamp_price_input_per_mtok(-1) == 0.0


def test_clamp_price_output_per_mtok():
    from app.config.spend_limits import clamp_price_output_per_mtok

    assert clamp_price_output_per_mtok(5.0) == 5.0
    assert clamp_price_output_per_mtok(50) == 20.0
    assert clamp_price_output_per_mtok(-1) == 0.0


def test_settings_post_init_clamps_spend():
    settings = Settings(
        ai_spend_alert_threshold_usd=99.0,
        ai_spend_hard_limit_usd=999.0,
        ai_price_input_usd_per_mtok=99.0,
        ai_price_output_usd_per_mtok=99.0,
    )
    settings.__post_init__()
    assert settings.ai_spend_alert_threshold_usd == 25.0
    assert settings.ai_spend_hard_limit_usd == 200.0
    assert settings.ai_price_input_usd_per_mtok == 10.0
    assert settings.ai_price_output_usd_per_mtok == 20.0


def test_save_ingestion_settings_clamps_spend(tmp_path, restore_ingestion_env):
    env_path = tmp_path / ".env"
    env_path.write_text("POLLING_INTERVAL_SECONDS=60\n", encoding="utf-8")
    service = SettingsService(env_path=env_path)
    settings = service.save_ingestion_settings(
        {
            "monitored_folders": [{"mailbox": "", "folder": "Inbox"}],
            "polling_interval_seconds": 60,
            "initial_sync_period": "7d",
            "sqlite_db_path": "data/test.db",
            "log_dir": "logs",
            "log_level": "INFO",
            "ai_spend_alert_threshold_usd": 40,
            "ai_spend_hard_limit_usd": 350,
        }
    )
    assert settings.ai_spend_alert_threshold_usd == 25.0
    assert settings.ai_spend_hard_limit_usd == 200.0
    text = env_path.read_text(encoding="utf-8")
    assert "AI_SPEND_ALERT_THRESHOLD_USD=25.0" in text
    assert "AI_SPEND_HARD_LIMIT_USD=200.0" in text
