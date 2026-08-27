"""Read and write ingestion settings from the web UI."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path

from app.config.env_file import upsert_env_values
from app.config.spend_limits import (
    clamp_price_input_per_mtok,
    clamp_price_output_per_mtok,
    clamp_spend_alert_threshold,
    clamp_spend_hard_limit,
)
from app.config.settings import (
    AVAILABLE_AI_MAX_TOKENS_SET,
    AVAILABLE_CLAUDE_MODEL_IDS,
    DEFAULT_AI_MAX_TOKENS,
    DEFAULT_CLAUDE_MODEL,
    PROJECT_ROOT,
    VALID_SYNC_PERIODS,
    MonitoredFolder,
    Settings,
)
from app.database.repository import EmailRepository
from app.services.ingestion_service import IngestionService, ProcessingStats

logger = logging.getLogger(__name__)

VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class SettingsValidationError(ValueError):
    """Raised when submitted ingestion settings are invalid."""


class SettingsService:
    """Load Outlook folder options and persist ingestion settings to .env."""

    def __init__(self, env_path: Path | None = None) -> None:
        self._env_path = env_path if env_path is not None else PROJECT_ROOT / ".env"

    def relative_db_path(self, settings: Settings) -> str:
        return Settings.display_path(settings.sqlite_db_path)

    def relative_log_dir(self, settings: Settings) -> str:
        return Settings.display_path(settings.log_dir)

    def list_outlook_folders(self) -> dict:
        """Discover mail folders from the local Outlook profile."""
        try:
            from app.email.outlook_provider import OutlookEmailProvider
        except Exception as exc:
            return {
                "folders": [],
                "error": f"Outlook provider is unavailable: {exc}",
            }

        provider = OutlookEmailProvider()
        try:
            provider.connect()
            folders = provider.list_mail_folders()
            return {"folders": folders, "error": None}
        except Exception as exc:
            logger.warning("Could not list Outlook folders: %s", exc)
            return {
                "folders": [],
                "error": (
                    "Could not read folders from Outlook. Make sure Outlook Desktop "
                    "is installed and signed in. You can still type folder names "
                    "exactly as they appear in Outlook."
                ),
            }
        finally:
            try:
                provider.disconnect()
            except Exception:
                pass

    def save_ingestion_settings(self, payload: dict) -> Settings:
        """Validate, write .env, update process env, and reload settings."""
        folders = self._normalize_folders(payload.get("monitored_folders"))
        polling = self._parse_positive_int(
            payload.get("polling_interval_seconds"),
            "polling_interval_seconds",
            minimum=5,
        )
        sync_period = str(payload.get("initial_sync_period", "")).strip().lower()
        if sync_period not in VALID_SYNC_PERIODS:
            raise SettingsValidationError(
                f"initial_sync_period must be one of: {', '.join(sorted(VALID_SYNC_PERIODS))}"
            )

        db_path = str(payload.get("sqlite_db_path", "")).strip()
        if not db_path:
            raise SettingsValidationError("sqlite_db_path is required")

        log_dir = str(payload.get("log_dir", "")).strip()
        if not log_dir:
            raise SettingsValidationError("log_dir is required")

        log_level = str(payload.get("log_level", "INFO")).strip().upper()
        if log_level not in VALID_LOG_LEVELS:
            raise SettingsValidationError(
                f"log_level must be one of: {', '.join(sorted(VALID_LOG_LEVELS))}"
            )

        web_page_size = self._parse_positive_int(
            payload.get("web_page_size", 25),
            "web_page_size",
            minimum=5,
        )
        web_refresh = self._parse_non_negative_int(
            payload.get("web_refresh_interval_seconds", 0),
            "web_refresh_interval_seconds",
        )
        web_live_poll = self._parse_non_negative_int(
            payload.get("web_live_poll_seconds", 10),
            "web_live_poll_seconds",
        )
        email_undo_expires = self._parse_positive_int(
            payload.get("email_undo_expires_seconds", 120),
            "email_undo_expires_seconds",
            minimum=15,
        )
        if email_undo_expires > 600:
            raise SettingsValidationError(
                "email_undo_expires_seconds must be between 15 and 600"
            )
        email_confirm_delete = self._parse_bool(
            payload.get("email_confirm_delete", True),
            "email_confirm_delete",
        )
        email_selection_dock = self._parse_bool(
            payload.get("email_selection_dock", True),
            "email_selection_dock",
        )

        claude_model = str(payload.get("claude_model") or DEFAULT_CLAUDE_MODEL).strip()
        if claude_model not in AVAILABLE_CLAUDE_MODEL_IDS:
            raise SettingsValidationError(
                "claude_model must be one of the models listed in Settings"
            )

        ai_max_tokens = self._parse_positive_int(
            payload.get("ai_max_tokens", DEFAULT_AI_MAX_TOKENS),
            "ai_max_tokens",
            minimum=1,
        )
        if ai_max_tokens not in AVAILABLE_AI_MAX_TOKENS_SET:
            raise SettingsValidationError(
                "ai_max_tokens must be one of: 1024, 2048, 4096, 8192"
            )

        ai_auto_process = self._parse_bool(payload.get("ai_auto_process", False), "ai_auto_process")
        max_ai_retries = self._parse_positive_int(
            payload.get("max_ai_retries", 3),
            "max_ai_retries",
            minimum=1,
        )
        if max_ai_retries > 3:
            raise SettingsValidationError("max_ai_retries must be 1, 2, or 3")
        ai_processing_interval = self._parse_positive_int(
            payload.get("ai_processing_interval", 30),
            "ai_processing_interval",
            minimum=15,
        )
        if ai_processing_interval > 90:
            raise SettingsValidationError("ai_processing_interval must be between 15 and 90")
        ai_confidence = self._parse_confidence(payload.get("ai_confidence_threshold", 0.8))
        allow_dev_tools = self._parse_bool(payload.get("allow_dev_tools", False), "allow_dev_tools")
        ai_spend_alert_threshold_usd = clamp_spend_alert_threshold(
            payload.get("ai_spend_alert_threshold_usd", 0)
        )
        ai_spend_hard_limit_usd = clamp_spend_hard_limit(
            payload.get("ai_spend_hard_limit_usd", 0)
        )
        ai_spend_alert_email = str(payload.get("ai_spend_alert_email") or "").strip()
        ai_spend_alert_cooldown_hours = self._parse_positive_int(
            payload.get("ai_spend_alert_cooldown_hours", 24),
            "ai_spend_alert_cooldown_hours",
            minimum=1,
        )
        ai_price_input = clamp_price_input_per_mtok(
            payload.get("ai_price_input_usd_per_mtok", 0)
        )
        ai_price_output = clamp_price_output_per_mtok(
            payload.get("ai_price_output_usd_per_mtok", 0)
        )
        if ai_price_input <= 0:
            ai_price_input = 1.0
        if ai_price_output <= 0:
            ai_price_output = 5.0
        ai_stuck = self._parse_positive_int(
            payload.get("ai_stuck_processing_timeout_seconds", 600),
            "ai_stuck_processing_timeout_seconds",
            minimum=60,
        )

        updates = {
            "MONITORED_FOLDERS": json.dumps(
                [{"mailbox": f.mailbox, "folder": f.folder} for f in folders],
                separators=(",", ":"),
            ),
            "POLLING_INTERVAL_SECONDS": str(polling),
            "INITIAL_SYNC_PERIOD": sync_period,
            "SQLITE_DB_PATH": db_path.replace("\\", "/"),
            "LOG_DIR": log_dir.replace("\\", "/"),
            "LOG_LEVEL": log_level,
            "WEB_PAGE_SIZE": str(web_page_size),
            "WEB_REFRESH_INTERVAL_SECONDS": str(web_refresh),
            "WEB_LIVE_POLL_SECONDS": str(web_live_poll),
            "EMAIL_UNDO_EXPIRES_SECONDS": str(email_undo_expires),
            "EMAIL_CONFIRM_DELETE": "true" if email_confirm_delete else "false",
            "EMAIL_SELECTION_DOCK": "true" if email_selection_dock else "false",
            "CLAUDE_MODEL": claude_model,
            "AI_MAX_TOKENS": str(ai_max_tokens),
            "AI_AUTO_PROCESS": "true" if ai_auto_process else "false",
            "MAX_AI_RETRIES": str(max_ai_retries),
            "AI_PROCESSING_INTERVAL": str(ai_processing_interval),
            "AI_CONFIDENCE_THRESHOLD": str(ai_confidence),
            "ALLOW_DEV_TOOLS": "true" if allow_dev_tools else "false",
            "AI_SPEND_ALERT_THRESHOLD_USD": str(ai_spend_alert_threshold_usd),
            "AI_SPEND_HARD_LIMIT_USD": str(ai_spend_hard_limit_usd),
            "AI_SPEND_ALERT_EMAIL": ai_spend_alert_email,
            "AI_SPEND_ALERT_COOLDOWN_HOURS": str(ai_spend_alert_cooldown_hours),
            "AI_PRICE_INPUT_USD_PER_MTOK": str(ai_price_input),
            "AI_PRICE_OUTPUT_USD_PER_MTOK": str(ai_price_output),
            "AI_STUCK_PROCESSING_TIMEOUT_SECONDS": str(ai_stuck),
        }

        upsert_env_values(self._env_path, updates)
        for key, value in updates.items():
            os.environ[key] = value

        import app.config.settings as settings_mod

        settings = Settings.from_env(env_file=self._env_path)
        settings_mod._settings = settings
        settings.ensure_directories()
        logger.info("Settings saved to %s", self._env_path)
        return settings

    @staticmethod
    def ingestion_fields_changed(before: Settings, after: Settings) -> bool:
        """True when saved values require the Outlook ingestion process to reload."""
        return (
            before.monitored_folders != after.monitored_folders
            or before.polling_interval_seconds != after.polling_interval_seconds
            or before.initial_sync_period != after.initial_sync_period
            or before.sqlite_db_path != after.sqlite_db_path
            or before.log_dir != after.log_dir
            or before.log_level != after.log_level
            or before.ai_auto_process != after.ai_auto_process
        )
    def clear_database(self, repository: EmailRepository) -> dict[str, int]:
        """Remove all emails, AI analyses, and reset the live-update counter."""
        counts = repository.clear_all_testing_data()
        logger.warning(
            "Testing database clear: emails_deleted=%d analyses_deleted=%d",
            counts["emails_deleted"],
            counts["analyses_deleted"],
        )
        return counts

    def sync_from_outlook(
        self,
        settings: Settings,
        repository: EmailRepository,
    ) -> tuple[ProcessingStats, datetime | None]:
        """
        Run a one-shot Outlook fetch for all monitored folders.

        Uses settings.get_sync_cutoff() (INITIAL_SYNC_PERIOD).
        """
        from app.email.outlook_provider import OutlookEmailProvider

        provider = OutlookEmailProvider()
        service = IngestionService(
            settings=settings,
            provider=provider,
            repository=repository,
        )
        since = settings.get_sync_cutoff()
        try:
            provider.connect()
            stats = service.run_sync_once(since=since)
            logger.info(
                "Manual Outlook sync: discovered=%d processed=%d skipped=%d failed=%d since=%s",
                stats.discovered,
                stats.processed,
                stats.skipped_duplicate,
                stats.failed,
                since.isoformat() if since else "all",
            )
            return stats, since
        finally:
            try:
                provider.disconnect()
            except Exception:
                pass

    @staticmethod
    def _normalize_folders(raw) -> list[MonitoredFolder]:
        if not isinstance(raw, list) or not raw:
            raise SettingsValidationError("At least one monitored folder is required")
        folders: list[MonitoredFolder] = []
        seen: set[tuple[str, str]] = set()
        for item in raw:
            if not isinstance(item, dict):
                raise SettingsValidationError("Each folder entry must be an object")
            mailbox = str(item.get("mailbox", "")).strip()
            folder = str(item.get("folder", "")).strip()
            if not folder:
                raise SettingsValidationError("Each monitored folder needs a folder name")
            key = (mailbox.lower(), folder.lower())
            if key in seen:
                continue
            seen.add(key)
            folders.append(MonitoredFolder(mailbox=mailbox, folder=folder))
        return folders

    @staticmethod
    def _parse_positive_int(value, name: str, minimum: int) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise SettingsValidationError(f"{name} must be an integer") from exc
        if parsed < minimum:
            raise SettingsValidationError(f"{name} must be at least {minimum}")
        return parsed

    @staticmethod
    def _parse_non_negative_int(value, name: str) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise SettingsValidationError(f"{name} must be an integer") from exc
        if parsed < 0:
            raise SettingsValidationError(f"{name} must be 0 or greater")
        return parsed

    @staticmethod
    def _parse_bool(value, name: str) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        text = str(value).strip().lower()
        if text in {"true", "1", "yes", "on"}:
            return True
        if text in {"false", "0", "no", "off", ""}:
            return False
        raise SettingsValidationError(f"{name} must be true or false")

    @staticmethod
    def _parse_confidence(value) -> float:
        try:
            parsed = float(value)
        except (TypeError, ValueError) as exc:
            raise SettingsValidationError(
                "ai_confidence_threshold must be a number between 0 and 1"
            ) from exc
        if parsed < 0.0 or parsed > 1.0:
            raise SettingsValidationError(
                "ai_confidence_threshold must be between 0.0 and 1.0"
            )
        return round(parsed, 4)