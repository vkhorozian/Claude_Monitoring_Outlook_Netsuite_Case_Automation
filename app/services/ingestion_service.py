"""Email ingestion orchestration service."""

from __future__ import annotations

import logging
import signal
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config.settings import Settings
from app.database.connection import DatabaseConnection
from app.database.repository import EmailRepository
from app.email.models import PROCESSING_STATUS_FAILED, PROCESSING_STATUS_SUCCESS
from app.email.parser import EmailParser
from app.email.provider import EmailProvider
from app.processing.dataframe_processor import DataFrameProcessor

logger = logging.getLogger(__name__)

# Outlook Restrict/ReceivedTime can miss items that arrive around the poll
# boundary. Re-scan a lookback window and rely on duplicate detection.
POLL_LOOKBACK = timedelta(minutes=30)


@dataclass
class ProcessingStats:
    """Counters for a processing run."""

    discovered: int = 0
    processed: int = 0
    skipped_duplicate: int = 0
    failed: int = 0

    def merge(self, other: ProcessingStats) -> None:
        self.discovered += other.discovered
        self.processed += other.processed
        self.skipped_duplicate += other.skipped_duplicate
        self.failed += other.failed


@dataclass
class IngestionService:
    """Orchestrates email fetching, parsing, and storage."""

    settings: Settings
    provider: EmailProvider
    repository: EmailRepository
    parser: EmailParser = field(default_factory=EmailParser)
    _running: bool = field(default=False, init=False)
    _last_poll_time: datetime | None = field(default=None, init=False)
    _ai_worker: object | None = field(default=None, init=False)
    _boot_db_path: Path | None = field(default=None, init=False)
    _boot_log_dir: Path | None = field(default=None, init=False)

    def start(self) -> None:
        """Start initial sync and continuous monitoring."""
        self._running = True
        self._boot_db_path = self.settings.sqlite_db_path.resolve()
        self._boot_log_dir = self.settings.log_dir.resolve()
        self._register_signal_handlers()

        logger.info("Starting email ingestion service")
        folder_labels = [
            f"{f.mailbox or 'default'}/{f.folder}" for f in self.settings.monitored_folders
        ]
        logger.info(
            "Monitoring %d folder(s): %s | poll interval=%ds, initial sync=%s",
            len(self.settings.monitored_folders),
            ", ".join(folder_labels),
            self.settings.polling_interval_seconds,
            self.settings.initial_sync_period,
        )

        try:
            self.provider.connect()
        except Exception as exc:
            logger.error("Outlook connection failed: %s", exc)
            raise

        # Signal readiness as soon as Outlook is connected and settings are loaded.
        from app.services.ingestion_process import write_ready

        write_ready()

        try:
            sync_cutoff = self.settings.get_sync_cutoff()
            logger.info(
                "Starting initial synchronization (period=%s, cutoff=%s)",
                self.settings.initial_sync_period,
                sync_cutoff.isoformat() if sync_cutoff else "all",
            )
            initial_stats = self._process_all_folders(since=sync_cutoff)
            self._log_stats("Initial sync complete", initial_stats)

            self._last_poll_time = datetime.now(timezone.utc)
            logger.info("Entering continuous monitoring mode")

            while self._running:
                self._try_reload_settings()
                if not self._running:
                    break
                poll_since = self._last_poll_time - POLL_LOOKBACK
                poll_stats = self._process_all_folders(since=poll_since)
                self._log_stats("Poll cycle complete", poll_stats)
                self._last_poll_time = datetime.now(timezone.utc)

                if not self._running:
                    break

                logger.debug(
                    "Waiting %d seconds until next poll",
                    self.settings.polling_interval_seconds,
                )
                self._interruptible_sleep(self.settings.polling_interval_seconds)

        finally:
            self.provider.disconnect()
            logger.info("Email ingestion service stopped")

    def stop(self) -> None:
        """Signal the service to stop after the current cycle."""
        logger.info("Shutdown requested")
        self._running = False

    def run_sync_once(self, since: datetime | None = None) -> ProcessingStats:
        """
        Fetch and store emails for all monitored folders once.

        Outlook must already be connected on self.provider.
        Uses settings.get_sync_cutoff() when since is None.
        """
        if since is None:
            since = self.settings.get_sync_cutoff()
        return self._process_all_folders(since=since)

    def _process_all_folders(self, since: datetime | None) -> ProcessingStats:
        total_stats = ProcessingStats()
        for folder_config in self.settings.monitored_folders:
            mailbox = folder_config.mailbox
            folder = folder_config.folder
            logger.info("Processing folder mailbox=%r folder=%r", mailbox or "default", folder)
            try:
                stats = self._process_folder(mailbox, folder, since)
                total_stats.merge(stats)
            except Exception as exc:
                logger.error(
                    "Failed to process folder mailbox=%r folder=%r: %s",
                    mailbox or "default",
                    folder,
                    exc,
                )
        return total_stats

    def _process_folder(
        self,
        mailbox: str,
        folder: str,
        since: datetime | None,
    ) -> ProcessingStats:
        stats = ProcessingStats()
        try:
            raw_emails = self.provider.fetch_emails(mailbox, folder, since=since)
        except Exception as exc:
            logger.error(
                "Failed to fetch emails from mailbox=%r folder=%r: %s",
                mailbox or "default",
                folder,
                exc,
            )
            return stats

        stats.discovered = len(raw_emails)
        logger.info("Discovered %d email(s) in folder %r", stats.discovered, folder)

        for raw in raw_emails:
            try:
                result = self._process_single_email(raw)
                if result == "processed":
                    stats.processed += 1
                elif result == "skipped":
                    stats.skipped_duplicate += 1
                elif result == "failed":
                    stats.failed += 1
            except Exception as exc:
                stats.failed += 1
                logger.exception(
                    "Unexpected error processing email entry_id=%s: %s",
                    raw.entry_id,
                    exc,
                )

        return stats

    def _process_single_email(self, raw) -> str:
        """Process one email. Returns 'processed', 'skipped', or 'failed'."""
        normalized = self.parser.parse_safe(raw)

        if self.repository.exists(normalized.email_id):
            logger.debug(
                "Duplicate email skipped: id=%s subject=%r",
                normalized.email_id,
                normalized.subject,
            )
            return "skipped"

        if normalized.processing_status == PROCESSING_STATUS_FAILED:
            inserted = self.repository.insert(normalized)
            if inserted:
                logger.warning(
                    "Stored failed email: id=%s error=%s",
                    normalized.email_id,
                    normalized.error_message,
                )
            return "failed"

        inserted = self.repository.insert(normalized)
        if inserted:
            logger.info(
                "Processed email: id=%s subject=%r from=%s",
                normalized.email_id,
                normalized.subject,
                normalized.sender_email or normalized.sender_name,
            )
            df = DataFrameProcessor.records_to_dataframe([normalized])
            logger.debug("DataFrame row created with %d columns", len(df.columns))
            try:
                self.repository.increment_new_email_count()
            except Exception as exc:
                logger.warning("Failed to increment new email counter: %s", exc)
            if self.settings.ai_auto_process and self._ai_worker is not None:
                try:
                    self._ai_worker.queue_email(normalized.email_id)
                except Exception as exc:
                    logger.warning("Failed to queue email for AI processing: %s", exc)
            return "processed"

        return "skipped"

    def _try_reload_settings(self) -> bool:
        """Apply a pending .env reload between poll cycles. Returns True if a marker was handled."""
        from app.services import ingestion_process as ip

        if not ip.reload_requested():
            return False

        try:
            new_settings = Settings.from_env()
        except Exception as exc:
            logger.error("Failed to reload ingestion settings: %s", exc)
            ip.clear_reload_marker()
            ip.write_reload_status(
                ip.STATUS_FAILED,
                f"Failed to reload settings: {exc}",
            )
            return True

        boot_db = self._boot_db_path or self.settings.sqlite_db_path.resolve()
        boot_log = self._boot_log_dir or self.settings.log_dir.resolve()
        if (
            new_settings.sqlite_db_path.resolve() != boot_db
            or new_settings.log_dir.resolve() != boot_log
        ):
            message = (
                "Restart start.bat to apply the database/log path change. "
                "Folder and polling changes were not applied to this process."
            )
            logger.warning(message)
            ip.clear_reload_marker()
            ip.write_reload_status(ip.STATUS_FAILED, message)
            return True

        self.settings = new_settings
        try:
            logging.getLogger().setLevel(getattr(logging, new_settings.log_level, logging.INFO))
        except (TypeError, ValueError):
            pass
        folder_labels = [
            f"{f.mailbox or 'default'}/{f.folder}" for f in new_settings.monitored_folders
        ]
        logger.info(
            "Ingestion settings reloaded: folders=%s poll_interval=%ds log_level=%s",
            ", ".join(folder_labels),
            new_settings.polling_interval_seconds,
            new_settings.log_level,
        )
        ip.clear_reload_marker()
        ip.write_reload_status(ip.STATUS_APPLIED, "Ingestion settings applied")
        return True

    def _interruptible_sleep(self, seconds: int) -> None:
        """Sleep in small increments so shutdown and settings reload stay responsive."""
        end_time = time.monotonic() + seconds
        while self._running and time.monotonic() < end_time:
            if self._try_reload_settings():
                return
            remaining = end_time - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(1.0, remaining))

    def _register_signal_handlers(self) -> None:
        def handle_signal(signum, frame):
            logger.info("Received signal %s", signum)
            self.stop()

        try:
            signal.signal(signal.SIGINT, handle_signal)
            signal.signal(signal.SIGTERM, handle_signal)
        except (ValueError, OSError):
            # Signal handlers may not be available in non-main threads.
            pass

    @staticmethod
    def _log_stats(message: str, stats: ProcessingStats) -> None:
        logger.info(
            "%s: discovered=%d processed=%d skipped_duplicate=%d failed=%d",
            message,
            stats.discovered,
            stats.processed,
            stats.skipped_duplicate,
            stats.failed,
        )


def create_ingestion_service(settings: Settings, provider: EmailProvider) -> IngestionService:
    """Factory to create an IngestionService with database + AI queue dependencies."""
    from app.ai.queue import AnalysisQueue
    from app.database.repository import AIAnalysisRepository

    db = DatabaseConnection(settings.sqlite_db_path)
    db.connect()
    repository = EmailRepository(db)
    service = IngestionService(settings=settings, provider=provider, repository=repository)
    # Attach queue so AI_AUTO_PROCESS actually works (worker process drains the table).
    service._ai_worker = AnalysisQueue(AIAnalysisRepository(db))
    return service
