"""FastAPI dependency injection."""

from __future__ import annotations

from functools import lru_cache

from app.config.settings import Settings, get_settings
from app.database.connection import DatabaseConnection
from app.database.ops_repository import OpsRepository
from app.database.repository import AIAnalysisRepository, EmailRepository
from app.services.ai_spend_service import AISpendService
from app.web.services.ai_service import AIService
from app.web.services.email_service import EmailService
from app.web.services.settings_service import SettingsService
from app.web.services.stats_service import StatsService


@lru_cache
def get_db_connection() -> DatabaseConnection:
    settings = get_settings(reload=True)
    db = DatabaseConnection(settings.sqlite_db_path)
    db.connect()
    return db


def get_repository() -> EmailRepository:
    return EmailRepository(get_db_connection())


def get_analysis_repository() -> AIAnalysisRepository:
    return AIAnalysisRepository(get_db_connection())


def get_ops_repository() -> OpsRepository:
    return OpsRepository(get_db_connection())


def get_spend_service() -> AISpendService:
    return AISpendService(get_app_settings(), get_ops_repository())


def get_email_service() -> EmailService:
    return EmailService(get_repository(), get_settings(reload=True))


def get_stats_service() -> StatsService:
    return StatsService(get_repository(), get_settings(reload=True))


def get_ai_service() -> AIService:
    from app.ai.provider import ClaudeProvider
    from app.ai.worker import AIWorker

    settings = get_settings(reload=True)
    email_repo = get_repository()
    analysis_repo = get_analysis_repository()
    ops_repo = get_ops_repository()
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
    return AIService(
        email_repository=email_repo,
        analysis_repository=analysis_repo,
        worker=worker,
    )


def get_app_settings() -> Settings:
    return get_settings(reload=True)


def get_settings_service() -> SettingsService:
    return SettingsService()


def require_developer_mode(settings: Settings | None = None) -> Settings:
    """Gate developer-only pages/APIs. Expandable to real admin auth later."""
    from fastapi import HTTPException

    current = settings or get_app_settings()
    if not current.developer_mode:
        raise HTTPException(status_code=403, detail="Developer Mode is required")
    return current
