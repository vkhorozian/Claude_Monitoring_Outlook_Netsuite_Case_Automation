"""Application entry point for email ingestion."""

from __future__ import annotations

import logging
import sys

from app.config.logging_setup import setup_logging
from app.config.settings import get_settings
from app.email.outlook_provider import OutlookEmailProvider
from app.services.ingestion_process import clear_owned_markers, write_pid
from app.services.ingestion_service import create_ingestion_service

logger = logging.getLogger(__name__)


def main() -> int:
    """Run the email ingestion service."""
    settings = get_settings()
    settings.ensure_directories()
    setup_logging(settings.log_dir, settings.log_level, name="ingest")

    logger.info("Application starting")
    logger.info("Database path: %s", settings.sqlite_db_path)
    logger.info("Log directory: %s", settings.log_dir)

    # Claim ownership early so the web UI can track this process during Outlook connect.
    write_pid()

    provider = OutlookEmailProvider()
    service = create_ingestion_service(settings, provider)

    try:
        service.start()
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        service.stop()
    except Exception as exc:
        logger.exception("Application error: %s", exc)
        return 1
    finally:
        # Only clear markers if we still own them (restart race protection).
        clear_owned_markers()
        logger.info("Application shutdown complete")

    return 0


if __name__ == "__main__":
    sys.exit(main())
