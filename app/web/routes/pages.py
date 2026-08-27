"""HTML page routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.database.query_builder import EmailQueryParams
from app.config.settings import (
    AVAILABLE_AI_MAX_TOKENS,
    AVAILABLE_CLAUDE_MODEL_IDS,
    AVAILABLE_CLAUDE_MODELS,
)
from app.config.spend_limits import (
    AI_PRICE_INPUT_MAX_USD_PER_MTOK,
    AI_PRICE_OUTPUT_MAX_USD_PER_MTOK,
    AI_SPEND_ALERT_THRESHOLD_MAX_USD,
    AI_SPEND_HARD_LIMIT_MAX_USD,
)
from app.web.dependencies import get_ai_service, get_email_service, get_app_settings, get_settings_service, get_stats_service
from app.web.services.ai_service import AIService
from app.web.query_params import build_query_params
from app.web.services.email_service import EmailNotFoundError, EmailService
from app.web.services.settings_service import SettingsService
from app.web.services.stats_service import StatsService

router = APIRouter(tags=["pages"])


def _resolve_dashboard_folder(
    folder: str | None,
    folders: list[str],
) -> str | None:
    if not folder or not folder.strip():
        return None
    selected = folder.strip()
    if selected not in folders:
        return None
    return selected


@router.get("/")
def dashboard(
    request: Request,
    stats_service: Annotated[StatsService, Depends(get_stats_service)],
    ai_service: Annotated[AIService, Depends(get_ai_service)],
    folder: str | None = Query(default=None),
):
    templates = request.app.state.templates
    settings = request.app.state.settings
    folders = stats_service.get_folder_options()
    selected_folder = _resolve_dashboard_folder(folder, folders)
    stats = stats_service.get_dashboard_stats(folder=selected_folder)
    recent_emails = stats_service.get_recent_emails(limit=10, folder=selected_folder)
    ai_stats = ai_service.get_stats(folder=selected_folder)
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "title": "Dashboard",
            "stats": stats,
            "recent_emails": recent_emails,
            "ai_stats": ai_stats,
            "settings": settings,
            "folders": folders,
            "selected_folder": selected_folder,
        },
    )


@router.get("/emails")
def email_list(
    request: Request,
    email_service: Annotated[EmailService, Depends(get_email_service)],
    params: Annotated[EmailQueryParams, Depends(build_query_params)],
):
    templates = request.app.state.templates
    settings = request.app.state.settings
    result = email_service.list_emails(params)
    filter_options = email_service.get_filter_options()
    return templates.TemplateResponse(
        request,
        "emails.html",
        {
            "title": "Emails",
            "result": result,
            "params": params,
            "filter_options": filter_options,
            "settings": settings,
        },
    )


@router.get("/emails/{email_id}")
def email_detail(
    request: Request,
    email_id: str,
    email_service: Annotated[EmailService, Depends(get_email_service)],
    ai_service: Annotated[AIService, Depends(get_ai_service)],
):
    templates = request.app.state.templates
    settings = request.app.state.settings
    try:
        email = email_service.get_email_detail(email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    analysis = ai_service.get_analysis(email_id)
    conversation_messages = email_service.get_conversation_messages(email_id)
    from app.web.dependencies import get_ops_repository

    case_link = get_ops_repository().get_case_link(email_id)
    return templates.TemplateResponse(
        request,
        "email_detail.html",
        {
            "title": email.get("subject") or "Email Detail",
            "email": email,
            "analysis": analysis,
            "conversation_messages": conversation_messages,
            "case_link": case_link,
            "settings": settings,
        },
    )


@router.get("/sandbox")
def sandbox_page(
    request: Request,
    stats_service: Annotated[StatsService, Depends(get_stats_service)],
    ai_service: Annotated[AIService, Depends(get_ai_service)],
):
    from app.web.dependencies import require_developer_mode

    require_developer_mode()
    templates = request.app.state.templates
    settings = request.app.state.settings
    stats = stats_service.get_dashboard_stats()
    ai_stats = ai_service.get_stats()
    return templates.TemplateResponse(
        request,
        "sandbox.html",
        {
            "title": "Sandbox",
            "stats": stats,
            "ai_stats": ai_stats,
            "settings": settings,
        },
    )


@router.get("/ai-metrics")
def ai_metrics_page(request: Request):
    from app.web.dependencies import require_developer_mode

    settings = require_developer_mode()
    templates = request.app.state.templates
    return templates.TemplateResponse(
        request,
        "ai_metrics.html",
        {"title": "AI Metrics", "settings": settings},
    )


@router.get("/ns-specs")
def ns_specs_page(request: Request):
    from app.web.dependencies import require_developer_mode

    settings = require_developer_mode()
    templates = request.app.state.templates
    return templates.TemplateResponse(
        request,
        "ns_specs.html",
        {
            "title": "NS Specs",
            "settings": settings,
            "netsuite_configured": settings.netsuite_configured,
        },
    )


@router.get("/emails/{email_id}/resolve")
def resolve_page(
    request: Request,
    email_id: str,
    email_service: Annotated[EmailService, Depends(get_email_service)],
    ai_service: Annotated[AIService, Depends(get_ai_service)],
):
    templates = request.app.state.templates
    settings = request.app.state.settings
    try:
        email = email_service.get_email_detail(email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    analysis = ai_service.get_analysis(email_id)
    from app.web.dependencies import get_ops_repository

    case_link = get_ops_repository().get_case_link(email_id)
    return templates.TemplateResponse(
        request,
        "resolve.html",
        {
            "title": "Resolve — " + (email.get("subject") or "Email"),
            "email": email,
            "analysis": analysis,
            "case_link": case_link,
            "settings": settings,
        },
    )


@router.get("/settings")
def settings_page(
    request: Request,
    settings_service: Annotated[SettingsService, Depends(get_settings_service)],
    settings: Annotated[object, Depends(get_app_settings)],
):
    templates = request.app.state.templates
    request.app.state.settings = settings
    return templates.TemplateResponse(
        request,
        "settings.html",
        {
            "title": "Settings",
            "settings": settings,
            "db_path_display": settings_service.relative_db_path(settings),
            "log_dir_display": settings_service.relative_log_dir(settings),
            "sync_periods": ["7d", "30d", "90d", "all"],
            "log_levels": ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
            "claude_models": AVAILABLE_CLAUDE_MODELS,
            "claude_model_ids": AVAILABLE_CLAUDE_MODEL_IDS,
            "ai_max_token_options": AVAILABLE_AI_MAX_TOKENS,
            "spend_limits": {
                "alert_max": int(AI_SPEND_ALERT_THRESHOLD_MAX_USD),
                "hard_max": int(AI_SPEND_HARD_LIMIT_MAX_USD),
                "price_input_max": int(AI_PRICE_INPUT_MAX_USD_PER_MTOK),
                "price_output_max": int(AI_PRICE_OUTPUT_MAX_USD_PER_MTOK),
            },
        },
    )
