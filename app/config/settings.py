"""Application configuration loaded from environment variables."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

from app.config.spend_limits import (
    clamp_price_input_per_mtok,
    clamp_price_output_per_mtok,
    clamp_spend_alert_threshold,
    clamp_spend_hard_limit,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

VALID_SYNC_PERIODS = {"7d", "30d", "90d", "all"}

# Curated Claude API model IDs for the Settings dropdown (label, model_id).
# Prefer stable API IDs from the installed Anthropic SDK / current docs.
AVAILABLE_CLAUDE_MODELS: tuple[tuple[str, str], ...] = (
    ("Haiku 4.5 (fast / low cost) — recommended", "claude-haiku-4-5-20251001"),
    ("Haiku 4.5 (alias)", "claude-haiku-4-5"),
    ("Sonnet 5 (balanced)", "claude-sonnet-5"),
    ("Sonnet 4.6", "claude-sonnet-4-6"),
    ("Sonnet 4.5", "claude-sonnet-4-5-20250929"),
    ("Opus 5 (highest quality)", "claude-opus-5"),
    ("Opus 4.8", "claude-opus-4-8"),
    ("Opus 4.7", "claude-opus-4-7"),
    ("Opus 4.6", "claude-opus-4-6"),
    ("Opus 4.5", "claude-opus-4-5-20251101"),
)

AVAILABLE_CLAUDE_MODEL_IDS = {model_id for _, model_id in AVAILABLE_CLAUDE_MODELS}
DEFAULT_CLAUDE_MODEL = "claude-haiku-4-5-20251001"

# Claude output token caps offered in Settings (API allows far higher; keep UI capped).
AVAILABLE_AI_MAX_TOKENS: tuple[int, ...] = (1024, 2048, 4096, 8192)
DEFAULT_AI_MAX_TOKENS = 2048
AVAILABLE_AI_MAX_TOKENS_SET = set(AVAILABLE_AI_MAX_TOKENS)


@dataclass(frozen=True)
class MonitoredFolder:
    """A mailbox and folder pair to monitor."""

    mailbox: str
    folder: str


@dataclass
class Settings:
    """Centralized application settings."""

    monitored_folders: list[MonitoredFolder] = field(default_factory=list)
    polling_interval_seconds: int = 60
    initial_sync_period: str = "7d"
    sqlite_db_path: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "emails.db")
    log_level: str = "INFO"
    log_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "logs")
    web_host: str = "127.0.0.1"
    web_port: int = 8000
    web_page_size: int = 25
    web_refresh_interval_seconds: int = 0
    web_live_poll_seconds: int = 10
    # Emails list UX
    email_undo_expires_seconds: int = 120
    email_confirm_delete: bool = True
    email_selection_dock: bool = True
    # AI / Claude settings
    anthropic_api_key: str = ""
    claude_model: str = DEFAULT_CLAUDE_MODEL
    ai_max_tokens: int = DEFAULT_AI_MAX_TOKENS
    ai_auto_process: bool = True
    max_ai_retries: int = 3
    ai_processing_interval: int = 30
    ai_confidence_threshold: float = 0.8
    allow_dev_tools: bool = False
    # AI spend / pricing (estimates only)
    ai_price_input_usd_per_mtok: float = 1.0
    ai_price_output_usd_per_mtok: float = 5.0
    ai_model_pricing_json: str = ""
    ai_model_pricing: dict = field(default_factory=dict)
    ai_spend_alert_threshold_usd: float = 10.0
    ai_spend_hard_limit_usd: float = 50.0
    ai_spend_alert_email: str = "you@example.com"
    ai_spend_alert_cooldown_hours: int = 24
    ai_stuck_processing_timeout_seconds: int = 600
    # NetSuite TBA (never logged)
    netsuite_account_id: str = ""
    netsuite_consumer_key: str = ""
    netsuite_consumer_secret: str = ""
    netsuite_token_id: str = ""
    netsuite_token_secret: str = ""

    @property
    def developer_mode(self) -> bool:
        """Alias for allow_dev_tools — future admin gate point."""
        return self.allow_dev_tools

    @property
    def netsuite_configured(self) -> bool:
        return all(
            [
                self.netsuite_account_id,
                self.netsuite_consumer_key,
                self.netsuite_consumer_secret,
                self.netsuite_token_id,
                self.netsuite_token_secret,
            ]
        )

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> Settings:
        """Load settings from environment variables and optional .env file."""
        if env_file is None:
            env_file = PROJECT_ROOT / ".env"
        if env_file.exists():
            load_dotenv(env_file, override=True)

        monitored_folders = cls._parse_monitored_folders(
            os.getenv("MONITORED_FOLDERS", '[{"mailbox":"","folder":"Inbox"}]')
        )
        polling_interval = int(os.getenv("POLLING_INTERVAL_SECONDS", "60"))
        initial_sync_period = os.getenv("INITIAL_SYNC_PERIOD", "7d").strip().lower()
        if initial_sync_period not in VALID_SYNC_PERIODS:
            raise ValueError(
                f"Invalid INITIAL_SYNC_PERIOD: {initial_sync_period!r}. "
                f"Must be one of: {', '.join(sorted(VALID_SYNC_PERIODS))}"
            )

        db_path = Path(os.getenv("SQLITE_DB_PATH", "data/emails.db"))
        if not db_path.is_absolute():
            db_path = PROJECT_ROOT / db_path

        log_dir = Path(os.getenv("LOG_DIR", "logs"))
        if not log_dir.is_absolute():
            log_dir = PROJECT_ROOT / log_dir

        from app.ai.pricing import parse_model_pricing_json

        pricing_json = os.getenv("AI_MODEL_PRICING_JSON", "")
        settings = cls(
            monitored_folders=monitored_folders,
            polling_interval_seconds=polling_interval,
            initial_sync_period=initial_sync_period,
            sqlite_db_path=db_path,
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            log_dir=log_dir,
            # WEB_BIND_LAN=1 forces 0.0.0.0 even when .env sets WEB_HOST=127.0.0.1
            # (load_dotenv override=True would otherwise win over start_web_lan.bat).
            web_host=(
                "0.0.0.0"
                if os.getenv("WEB_BIND_LAN", "").strip().lower() in {"1", "true", "yes"}
                else os.getenv("WEB_HOST", "127.0.0.1")
            ),
            web_port=int(os.getenv("WEB_PORT", "8000")),
            web_page_size=int(os.getenv("WEB_PAGE_SIZE", "25")),
            web_refresh_interval_seconds=int(os.getenv("WEB_REFRESH_INTERVAL_SECONDS", "0")),
            web_live_poll_seconds=int(os.getenv("WEB_LIVE_POLL_SECONDS", "10")),
            email_undo_expires_seconds=int(os.getenv("EMAIL_UNDO_EXPIRES_SECONDS", "120")),
            email_confirm_delete=os.getenv("EMAIL_CONFIRM_DELETE", "true").lower() == "true",
            email_selection_dock=os.getenv("EMAIL_SELECTION_DOCK", "true").lower() == "true",
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
            claude_model=os.getenv("CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL),
            ai_max_tokens=int(os.getenv("AI_MAX_TOKENS", str(DEFAULT_AI_MAX_TOKENS))),
            ai_auto_process=os.getenv("AI_AUTO_PROCESS", "true").lower() == "true",
            max_ai_retries=int(os.getenv("MAX_AI_RETRIES", "3")),
            ai_processing_interval=int(os.getenv("AI_PROCESSING_INTERVAL", "30")),
            ai_confidence_threshold=float(os.getenv("AI_CONFIDENCE_THRESHOLD", "0.8")),
            allow_dev_tools=(
                os.getenv("ALLOW_DEV_TOOLS", os.getenv("DEVELOPER_MODE", "false")).lower()
                == "true"
            ),
            ai_price_input_usd_per_mtok=float(
                os.getenv("AI_PRICE_INPUT_USD_PER_MTOK", "1.0")
            ),
            ai_price_output_usd_per_mtok=float(
                os.getenv("AI_PRICE_OUTPUT_USD_PER_MTOK", "5.0")
            ),
            ai_model_pricing_json=pricing_json,
            ai_model_pricing=parse_model_pricing_json(pricing_json),
            ai_spend_alert_threshold_usd=float(
                os.getenv("AI_SPEND_ALERT_THRESHOLD_USD", "10.0")
            ),
            ai_spend_hard_limit_usd=float(os.getenv("AI_SPEND_HARD_LIMIT_USD", "50.0")),
            ai_spend_alert_email=os.getenv(
                "AI_SPEND_ALERT_EMAIL", "you@example.com"
            ).strip()
            or "you@example.com",
            ai_spend_alert_cooldown_hours=int(
                os.getenv("AI_SPEND_ALERT_COOLDOWN_HOURS", "24")
            ),
            ai_stuck_processing_timeout_seconds=int(
                os.getenv("AI_STUCK_PROCESSING_TIMEOUT_SECONDS", "600")
            ),
            netsuite_account_id=os.getenv("NETSUITE_ACCOUNT_ID", "").strip(),
            netsuite_consumer_key=os.getenv("NETSUITE_CONSUMER_KEY", "").strip(),
            netsuite_consumer_secret=os.getenv("NETSUITE_CONSUMER_SECRET", "").strip(),
            netsuite_token_id=os.getenv("NETSUITE_TOKEN_ID", "").strip(),
            netsuite_token_secret=os.getenv("NETSUITE_TOKEN_SECRET", "").strip(),
        )
        settings.__post_init__()
        return settings

    def __post_init__(self) -> None:
        """Apply silent internal limits after load or construction."""
        if self.ai_max_tokens not in AVAILABLE_AI_MAX_TOKENS_SET:
            self.ai_max_tokens = DEFAULT_AI_MAX_TOKENS
        self.ai_spend_alert_threshold_usd = clamp_spend_alert_threshold(
            self.ai_spend_alert_threshold_usd
        )
        self.ai_spend_hard_limit_usd = clamp_spend_hard_limit(self.ai_spend_hard_limit_usd)
        self.ai_price_input_usd_per_mtok = clamp_price_input_per_mtok(
            self.ai_price_input_usd_per_mtok
        )
        self.ai_price_output_usd_per_mtok = clamp_price_output_per_mtok(
            self.ai_price_output_usd_per_mtok
        )

    @staticmethod
    def _parse_monitored_folders(raw: str) -> list[MonitoredFolder]:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"MONITORED_FOLDERS must be valid JSON: {exc}") from exc

        if not isinstance(parsed, list) or not parsed:
            raise ValueError("MONITORED_FOLDERS must be a non-empty JSON array")

        folders: list[MonitoredFolder] = []
        for item in parsed:
            if not isinstance(item, dict):
                raise ValueError("Each MONITORED_FOLDERS entry must be an object")
            mailbox = str(item.get("mailbox", "")).strip()
            folder = str(item.get("folder", "")).strip()
            if not folder:
                raise ValueError("Each MONITORED_FOLDERS entry must include a folder name")
            folders.append(MonitoredFolder(mailbox=mailbox, folder=folder))
        return folders

    def get_sync_cutoff(self) -> datetime | None:
        """Return the datetime cutoff for initial sync, or None for all emails."""
        if self.initial_sync_period == "all":
            return None

        days_map = {"7d": 7, "30d": 30, "90d": 90}
        days = days_map[self.initial_sync_period]
        return datetime.now(timezone.utc) - timedelta(days=days)

    def ensure_directories(self) -> None:
        """Create required data and log directories if they do not exist."""
        self.sqlite_db_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def display_path(path: Path) -> str:
        """Return a project-relative path when possible."""
        try:
            return path.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            return str(path)


_settings: Settings | None = None


def get_settings(reload: bool = False) -> Settings:
    """Return cached settings instance."""
    global _settings
    if _settings is None or reload:
        _settings = Settings.from_env()
    return _settings
