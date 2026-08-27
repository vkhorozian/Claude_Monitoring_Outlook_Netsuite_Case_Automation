"""Entry point for the standalone AI worker process."""

from __future__ import annotations

import logging
import signal
import sys

from app.config.logging_setup import setup_logging
from app.config.settings import get_settings
from app.database.connection import DatabaseConnection
from app.database.ops_repository import OpsRepository
from app.database.repository import AIAnalysisRepository, EmailRepository
from app.ai.provider import ClaudeProvider
from app.ai.worker import AIWorker
from app.services.ai_spend_service import AISpendService

logger = logging.getLogger(__name__)


def main() -> None:
    settings = get_settings()
    settings.ensure_directories()
    setup_logging(settings.log_dir, settings.log_level, name="ai_worker")

    if not settings.anthropic_api_key:
        logger.error(
            "ANTHROPIC_API_KEY is not set. "
            "Set it in .env before starting the AI worker."
        )
        sys.exit(1)

    db = DatabaseConnection(settings.sqlite_db_path)
    db.connect()

    email_repo = EmailRepository(db)
    analysis_repo = AIAnalysisRepository(db)
    ops_repo = OpsRepository(db)
    spend = AISpendService(settings, ops_repo)

    provider = ClaudeProvider(
        api_key=settings.anthropic_api_key,
        model=settings.claude_model,
        max_tokens=settings.ai_max_tokens,
    )

    worker = AIWorker(
        settings=settings,
        provider=provider,
        email_repository=email_repo,
        analysis_repository=analysis_repo,
        ops_repository=ops_repo,
        spend_service=spend,
    )

    def handle_signal(signum, frame):
        logger.info("Shutdown signal received")
        worker.stop()

    try:
        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)
    except (ValueError, OSError):
        pass

    logger.info(
        "AI Worker starting — model=%s max_tokens=%d auto_process=%s interval=%ds",
        settings.claude_model,
        settings.ai_max_tokens,
        settings.ai_auto_process,
        settings.ai_processing_interval,
    )

    worker.start()
    db.close()
    logger.info("AI Worker shut down cleanly")


if __name__ == "__main__":
    main()
