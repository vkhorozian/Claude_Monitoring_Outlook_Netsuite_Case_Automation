"""REST API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from app.database.query_builder import EmailQueryParams
from app.web.dependencies import get_ai_service, get_email_service, get_repository, get_settings_service, get_stats_service
from app.config.settings import get_settings
from app.database.repository import EmailRepository
from app.web.query_params import build_query_params
from app.web.schemas.email import (
    AIAnalysisResponse,
    AIAnalysisUpdateRequest,
    AIQueueResponse,
    AIStatsResponse,
    AnalyzeResponse,
    BulkAnalyzeEmailsRequest,
    BulkAnalyzeEmailsResponse,
    BulkDeleteEmailsRequest,
    BulkDeleteEmailsResponse,
    BulkPurgeDeletedEmailsRequest,
    BulkPurgeDeletedEmailsResponse,
    BulkUndoDeleteEmailsRequest,
    BulkUndoDeleteEmailsResponse,
    CancelAnalysisResponse,
    DatabaseClearRequest,
    DatabaseClearResponse,
    EmailDetailResponse,
    EmailListResponse,
    EmailUpdateRequest,
    FilterOptionsResponse,
    IngestionSettingsSaveResponse,
    IngestionSettingsUpdateRequest,
    IngestionStatusResponse,
    OutlookFoldersResponse,
    StatsResponse,
    SyncNowResponse,
)
from app.services.ingestion_process import get_ingestion_status, request_settings_reload
from app.web.services.ai_service import (
    AIService,
    AnalysisNotEditableError,
    AnalysisNotFoundError,
)
from app.web.services.email_service import EmailNotFoundError, EmailService
from app.web.services.settings_service import SettingsService, SettingsValidationError
from app.web.services.stats_service import StatsService

router = APIRouter(tags=["api"])


def _require_dev_tools() -> None:
    if not get_settings(reload=True).allow_dev_tools:
        raise HTTPException(
            status_code=403,
            detail="Dev tools are disabled. Set ALLOW_DEV_TOOLS=true in .env and restart the web server.",
        )


# ── Email CRUD ────────────────────────────────────────────────────────────────

@router.get("/stats", response_model=StatsResponse)
def get_stats(stats_service: Annotated[StatsService, Depends(get_stats_service)]):
    return stats_service.get_dashboard_stats()


@router.get("/emails", response_model=EmailListResponse)
def list_emails(
    email_service: Annotated[EmailService, Depends(get_email_service)],
    params: Annotated[EmailQueryParams, Depends(build_query_params)],
):
    return email_service.list_emails(params)


@router.get("/emails/{email_id}", response_model=EmailDetailResponse)
def get_email(
    email_id: str,
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    try:
        return email_service.get_email_detail(email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/emails/{email_id}", response_model=EmailDetailResponse)
def update_email(
    email_id: str,
    payload: EmailUpdateRequest,
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    try:
        return email_service.update_email(email_id, is_read=payload.is_read)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/emails/delete", response_model=BulkDeleteEmailsResponse)
def delete_emails(
    payload: BulkDeleteEmailsRequest,
    email_service: Annotated[EmailService, Depends(get_email_service)],
    request: Request,
):
    """Soft-delete selected emails so they can be undone briefly."""
    settings = getattr(request.app.state, "settings", None) or get_settings(reload=True)
    undo_seconds = max(15, min(600, int(settings.email_undo_expires_seconds or 120)))
    counts = email_service.delete_emails(payload.email_ids)
    if counts["emails_deleted"] == 0:
        return BulkDeleteEmailsResponse(
            deleted=False,
            emails_deleted=0,
            analyses_deleted=0,
            email_ids=[],
            undo_expires_seconds=undo_seconds,
            message="No matching emails were found to delete.",
        )
    minutes = undo_seconds // 60
    seconds = undo_seconds % 60
    if minutes and seconds:
        window_label = f"{minutes}m {seconds}s"
    elif minutes:
        window_label = f"{minutes} minute{'s' if minutes != 1 else ''}"
    else:
        window_label = f"{seconds} seconds"
    return BulkDeleteEmailsResponse(
        deleted=True,
        emails_deleted=counts["emails_deleted"],
        analyses_deleted=counts["analyses_deleted"],
        email_ids=counts.get("email_ids") or [],
        undo_expires_seconds=undo_seconds,
        message=(
            f"Removed {counts['emails_deleted']} email(s). "
            f"You can undo for {window_label}."
        ),
    )


@router.post("/emails/undo-delete", response_model=BulkUndoDeleteEmailsResponse)
def undo_delete_emails(
    payload: BulkUndoDeleteEmailsRequest,
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    """Restore soft-deleted emails within the undo window."""
    result = email_service.undo_delete_emails(payload.email_ids)
    if result["emails_restored"] == 0:
        return BulkUndoDeleteEmailsResponse(
            restored=False,
            emails_restored=0,
            email_ids=[],
            message="Nothing left to restore (already undone or permanently removed).",
        )
    return BulkUndoDeleteEmailsResponse(
        restored=True,
        emails_restored=result["emails_restored"],
        email_ids=result.get("email_ids") or [],
        message=f"Restored {result['emails_restored']} email(s).",
    )


@router.post("/emails/purge-deleted", response_model=BulkPurgeDeletedEmailsResponse)
def purge_deleted_emails(
    payload: BulkPurgeDeletedEmailsRequest,
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    """Permanently delete soft-deleted emails after the undo window expires."""
    result = email_service.purge_deleted_emails(payload.email_ids)
    if result["emails_deleted"] == 0:
        return BulkPurgeDeletedEmailsResponse(
            purged=False,
            emails_deleted=0,
            analyses_deleted=0,
            message="Nothing to purge.",
        )
    return BulkPurgeDeletedEmailsResponse(
        purged=True,
        emails_deleted=result["emails_deleted"],
        analyses_deleted=result["analyses_deleted"],
        message=(
            f"Permanently removed {result['emails_deleted']} email(s) "
            f"and {result['analyses_deleted']} analysis record(s)."
        ),
    )


@router.post("/emails/analyze", response_model=BulkAnalyzeEmailsResponse)
def analyze_emails_bulk(
    payload: BulkAnalyzeEmailsRequest,
    ai_service: Annotated[AIService, Depends(get_ai_service)],
):
    """Queue selected emails for AI analysis. Skips already analyzed or queued."""
    result = ai_service.queue_analyses_bulk(payload.email_ids)
    return BulkAnalyzeEmailsResponse(**result)


@router.get("/filters/options", response_model=FilterOptionsResponse)
def get_filter_options(
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    return email_service.get_filter_options()


# ── Live Update Signal ────────────────────────────────────────────────────────

@router.get("/events/count")
def get_event_count(
    repository: Annotated[EmailRepository, Depends(get_repository)],
):
    """Return the current new-email counter for live UI polling."""
    try:
        count = repository.get_new_email_count()
    except Exception:
        count = 0
    return {"count": count}


# ── AI Analysis ───────────────────────────────────────────────────────────────

@router.post("/emails/{email_id}/analyze", response_model=AnalyzeResponse)
def analyze_email(
    email_id: str,
    ai_service: Annotated[AIService, Depends(get_ai_service)],
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    """Queue an email for AI analysis. Returns immediately."""
    try:
        email_service.get_email_detail(email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    analysis_id, queued = ai_service.queue_analysis(email_id)
    if queued:
        return AnalyzeResponse(
            analysis_id=analysis_id,
            queued=True,
            message="Email queued for AI analysis.",
        )
    return AnalyzeResponse(
        analysis_id=analysis_id,
        queued=False,
        message="Email is already queued or being processed.",
    )


@router.get("/emails/{email_id}/analysis", response_model=AIAnalysisResponse)
def get_analysis(
    email_id: str,
    ai_service: Annotated[AIService, Depends(get_ai_service)],
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    """Return the latest AI analysis for an email."""
    try:
        email_service.get_email_detail(email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    result = ai_service.get_analysis(email_id)
    if result is None:
        raise HTTPException(status_code=404, detail="No AI analysis found for this email.")
    return result


@router.patch("/emails/{email_id}/analysis", response_model=AIAnalysisResponse)
def update_analysis(
    email_id: str,
    payload: AIAnalysisUpdateRequest,
    ai_service: Annotated[AIService, Depends(get_ai_service)],
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    """Save edited AI fields and optionally approve a review_required analysis."""
    try:
        email_service.get_email_detail(email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        return ai_service.update_analysis(email_id, payload)
    except AnalysisNotFoundError as exc:
        raise HTTPException(status_code=404, detail="No AI analysis found for this email.") from exc
    except AnalysisNotEditableError as exc:
        raise HTTPException(
            status_code=409,
            detail=f"Analysis cannot be edited while status is {exc.status!r}.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/emails/{email_id}/analysis/cancel", response_model=CancelAnalysisResponse)
def cancel_analysis(
    email_id: str,
    ai_service: Annotated[AIService, Depends(get_ai_service)],
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    """Cancel a pending or in-flight AI analysis for an email."""
    try:
        email_service.get_email_detail(email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    cancelled = ai_service.cancel_analysis(email_id)
    if cancelled:
        return CancelAnalysisResponse(
            cancelled=True,
            message="AI analysis cancelled.",
        )
    return CancelAnalysisResponse(
        cancelled=False,
        message="No pending or in-flight analysis to cancel.",
    )


@router.post("/emails/{email_id}/analysis/retry", response_model=AnalyzeResponse)
def retry_analysis(
    email_id: str,
    ai_service: Annotated[AIService, Depends(get_ai_service)],
    email_service: Annotated[EmailService, Depends(get_email_service)],
):
    """Queue a new AI analysis for a previously failed or completed email."""
    try:
        email_service.get_email_detail(email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    analysis_id, queued = ai_service.retry_analysis(email_id)
    return AnalyzeResponse(
        analysis_id=analysis_id,
        queued=queued,
        message="Retry queued." if queued else "Email not found.",
    )


@router.get("/ai/stats", response_model=AIStatsResponse)
def get_ai_stats(ai_service: Annotated[AIService, Depends(get_ai_service)]):
    return ai_service.get_stats()


@router.get("/ai/queue", response_model=AIQueueResponse)
def get_ai_queue(ai_service: Annotated[AIService, Depends(get_ai_service)]):
    return ai_service.get_queue()


@router.get("/settings/outlook-folders", response_model=OutlookFoldersResponse)
def list_outlook_folders(
    settings_service: Annotated[SettingsService, Depends(get_settings_service)],
):
    result = settings_service.list_outlook_folders()
    return OutlookFoldersResponse(**result)


@router.put("/settings/ingestion", response_model=IngestionSettingsSaveResponse)
def update_ingestion_settings(
    request: Request,
    payload: IngestionSettingsUpdateRequest,
    settings_service: Annotated[SettingsService, Depends(get_settings_service)],
):
    before = getattr(request.app.state, "settings", None) or get_settings(reload=True)
    try:
        settings = settings_service.save_ingestion_settings(payload.model_dump())
    except SettingsValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Failed to save settings.") from exc
    request.app.state.settings = settings

    needs_ingest_reload = SettingsService.ingestion_fields_changed(before, settings)
    # AI worker hot-reloads confidence/model/retries/interval/spend each cycle.
    # Ingest reload covers folders/polling/log + AI auto-queue toggle.
    ai_note = ""
    if (
        before.claude_model != settings.claude_model
        or before.ai_max_tokens != settings.ai_max_tokens
        or before.ai_confidence_threshold != settings.ai_confidence_threshold
        or before.max_ai_retries != settings.max_ai_retries
        or before.ai_processing_interval != settings.ai_processing_interval
    ):
        ai_note = (
            " AI worker picks up Claude / max tokens / confidence / retry / interval "
            "changes on its next cycle (no restart required)."
        )

    if needs_ingest_reload:
        result = request_settings_reload()
        message = result.message + ai_note
        return IngestionSettingsSaveResponse(
            saved=True,
            restarting=False,
            ingestion_running=result.ingestion_running,
            status=result.status,
            pid=result.pid,
            message=message.strip(),
        )

    return IngestionSettingsSaveResponse(
        saved=True,
        restarting=False,
        ingestion_running=False,
        status="ready",
        pid=None,
        message=("Settings saved." + ai_note).strip(),
    )


@router.get("/settings/ingestion/status", response_model=IngestionStatusResponse)
def ingestion_status():
    status = get_ingestion_status()
    return IngestionStatusResponse(**status.to_dict())


@router.post("/settings/database/clear", response_model=DatabaseClearResponse)
def clear_database(
    payload: DatabaseClearRequest,
    settings_service: Annotated[SettingsService, Depends(get_settings_service)],
    repository: Annotated[EmailRepository, Depends(get_repository)],
):
    """Delete all emails and AI analyses (testing only)."""
    _require_dev_tools()
    if payload.confirm != "DELETE":
        raise HTTPException(
            status_code=400,
            detail='Confirmation required: send {"confirm": "DELETE"}.',
        )
    counts = settings_service.clear_database(repository)
    return DatabaseClearResponse(
        cleared=True,
        emails_deleted=counts["emails_deleted"],
        analyses_deleted=counts["analyses_deleted"],
        message=(
            f"Deleted {counts['emails_deleted']} email(s) and "
            f"{counts['analyses_deleted']} analysis record(s)."
        ),
    )


@router.post("/settings/ingestion/sync-now", response_model=SyncNowResponse)
def sync_from_outlook_now(
    settings_service: Annotated[SettingsService, Depends(get_settings_service)],
    repository: Annotated[EmailRepository, Depends(get_repository)],
):
    """Fetch emails from Outlook for the configured initial sync period (testing only)."""
    _require_dev_tools()
    settings = get_settings(reload=True)
    try:
        stats, since = settings_service.sync_from_outlook(settings, repository)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Outlook sync failed: {exc}",
        ) from exc
    since_label = since.isoformat() if since else None
    return SyncNowResponse(
        discovered=stats.discovered,
        processed=stats.processed,
        skipped_duplicate=stats.skipped_duplicate,
        failed=stats.failed,
        since=since_label,
        initial_sync_period=settings.initial_sync_period,
        message=(
            f"Sync complete: {stats.processed} new, "
            f"{stats.skipped_duplicate} duplicate, {stats.failed} failed."
        ),
    )


# ── AI spend / metrics / NetSuite (phase 4) ───────────────────────────────────

@router.get("/ai/spend")
def get_ai_spend(
    spend_service: Annotated[object, Depends(lambda: None)] = None,
):
    from app.web.dependencies import get_spend_service

    return get_spend_service().pause_status()


@router.post("/ai/spend/pause")
def pause_ai_spend(payload: dict):
    from app.web.dependencies import get_spend_service

    paused = bool(payload.get("paused", True))
    reason = payload.get("reason")
    return get_spend_service().set_paused(paused, reason=reason, by="user")


@router.post("/ai/spend/reset-period")
def reset_ai_spend_period():
    from app.web.dependencies import get_ops_repository, get_spend_service

    _require_dev_tools()
    state = get_ops_repository().reset_spend_period()
    return {"reset": True, "spend_state": state}


@router.get("/ai/metrics")
def get_ai_metrics(period: str = "7d"):
    from datetime import datetime, timedelta, timezone

    from app.web.dependencies import get_ops_repository, require_developer_mode

    require_developer_mode()
    ops = get_ops_repository()
    since = None
    now = datetime.now(timezone.utc)
    if period == "today":
        since = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    elif period == "7d":
        since = (now - timedelta(days=7)).isoformat()
    elif period == "30d":
        since = (now - timedelta(days=30)).isoformat()
    # all → since None
    metrics = ops.usage_metrics(since=since)
    metrics["period"] = period
    return metrics


@router.post("/ai/metrics/clear")
def clear_ai_metrics(payload: dict):
    from app.web.dependencies import get_ops_repository, require_developer_mode

    require_developer_mode()
    if payload.get("confirm") != "DELETE":
        raise HTTPException(status_code=400, detail='Send {"confirm":"DELETE"}')
    deleted = get_ops_repository().clear_usage_events()
    return {"cleared": True, "deleted": deleted}


@router.get("/emails/{email_id}/netsuite")
def get_email_netsuite(email_id: str):
    from app.web.dependencies import get_ops_repository

    link = get_ops_repository().get_case_link(email_id)
    return {"case": link}


@router.post("/emails/{email_id}/netsuite/create")
def create_email_netsuite(email_id: str):
    from app.config.settings import get_settings
    from app.services.netsuite_bridge import create_case_for_email

    try:
        result = create_case_for_email(get_settings(reload=True), email_id, source="api")
        return {"ok": True, "case": result}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/emails/{email_id}/resolve")
def resolve_email(email_id: str, payload: dict):
    from app.config.settings import get_settings
    from app.services.netsuite_bridge import resolve_and_save_ids

    try:
        result = resolve_and_save_ids(
            get_settings(reload=True),
            email_id,
            ns_project_id=payload.get("ns_project_id"),
            ns_customer_id=payload.get("ns_customer_id"),
            ns_contact_id=payload.get("ns_contact_id"),
            ns_priority_id=payload.get("ns_priority_id"),
            ns_case_type_id=payload.get("ns_case_type_id"),
            ns_category_id=payload.get("ns_category_id"),
            ns_timezone_id=payload.get("ns_timezone_id"),
            field_updates={
                k: payload.get(k)
                for k in (
                    "summary",
                    "customer",
                    "customer_email",
                    "issue_description",
                    "priority",
                    "category",
                    "case_type",
                    "location",
                    "required_action",
                    "contact_name",
                    "contact_phone",
                )
                if k in payload
            },
            mark_ready=bool(payload.get("mark_ready", True)),
            create_case=bool(payload.get("create_case", False)),
        )
        return {"ok": True, **result}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/resolve/lookups/{kind}")
def resolve_lookups(
    kind: str,
    q: str = "",
    projectId: str | None = None,
    customerId: str | None = None,
):
    """Lookups for the human Resolve page (not developer-gated)."""
    from app.config.settings import get_settings
    from app.services.netsuite_bridge import build_netsuite_client

    settings = get_settings(reload=True)
    if not settings.netsuite_configured:
        raise HTTPException(status_code=400, detail="NetSuite is not configured")
    try:
        _conn, _cases, lookups = build_netsuite_client(settings)
        kind_l = kind.lower()
        if kind_l == "projects":
            result = lookups.search_projects(q or None)
        elif kind_l == "customers":
            result = lookups.search_customers(q or None)
        elif kind_l == "contacts":
            result = lookups.search_contacts(
                customer_id=customerId or None,
                project_id=projectId or None,
                q=q or None,
            )
        elif kind_l == "options":
            return {"items": lookups.options()}
        else:
            raise HTTPException(status_code=400, detail=f"Unknown lookup kind: {kind}")
        items = result.get("items", result) if isinstance(result, dict) else result
        return {"items": items}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/netsuite/connection")
def netsuite_connection_test():
    import time

    from app.config.settings import get_settings
    from app.services.netsuite_bridge import build_netsuite_client
    from app.web.dependencies import get_ops_repository, require_developer_mode

    require_developer_mode()
    settings = get_settings(reload=True)
    ops = get_ops_repository()
    started = time.perf_counter()
    try:
        conn, _cases, _lookups = build_netsuite_client(settings)
        payload = conn.test_connection()
        duration_ms = int((time.perf_counter() - started) * 1000)
        account = settings.netsuite_account_id
        masked = (account[:4] + "…" + account[-3:]) if len(account) > 8 else "***"
        ops.insert_ns_op(
            {
                "operation": "connection_test",
                "source": "ns_specs",
                "success": 1,
                "duration_ms": duration_ms,
                "response_summary": {"account_masked": masked, "total_cases": payload.get("total_cases")},
            }
        )
        return {
            "ok": True,
            "account_masked": masked,
            "duration_ms": duration_ms,
            "sandbox": "sb" in account.lower() or "_SB" in account.upper(),
            "total_cases": payload.get("total_cases"),
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        ops.insert_ns_op(
            {
                "operation": "connection_test",
                "source": "ns_specs",
                "success": 0,
                "duration_ms": duration_ms,
                "error_message": str(exc)[:1000],
            }
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/netsuite/lookups/{kind}")
def netsuite_lookups(
    kind: str,
    q: str = "",
    projectId: str | None = None,
    customerId: str | None = None,
):
    import time

    from app.config.settings import get_settings
    from app.services.netsuite_bridge import build_netsuite_client
    from app.web.dependencies import get_ops_repository, require_developer_mode

    require_developer_mode()
    settings = get_settings(reload=True)
    ops = get_ops_repository()
    started = time.perf_counter()
    try:
        _conn, _cases, lookups = build_netsuite_client(settings)
        kind_l = kind.lower()
        if kind_l == "projects":
            result = lookups.search_projects(q or None)
            items = result.get("items", result) if isinstance(result, dict) else result
        elif kind_l == "customers":
            result = lookups.search_customers(q or None)
            items = result.get("items", result) if isinstance(result, dict) else result
        elif kind_l == "contacts":
            result = lookups.search_contacts(
                customer_id=customerId or None,
                project_id=projectId or None,
                q=q or None,
            )
            items = result.get("items", result) if isinstance(result, dict) else result
        elif kind_l == "options":
            items = lookups.options()
        else:
            raise HTTPException(status_code=400, detail=f"Unknown lookup kind: {kind}")
        duration_ms = int((time.perf_counter() - started) * 1000)
        ops.insert_ns_op(
            {
                "operation": f"lookup_{kind_l}",
                "source": "ns_specs",
                "success": 1,
                "duration_ms": duration_ms,
                "request_summary": {"q": q},
            }
        )
        return {"items": items, "duration_ms": duration_ms}
    except HTTPException:
        raise
    except Exception as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        ops.insert_ns_op(
            {
                "operation": f"lookup_{kind}",
                "source": "ns_specs",
                "success": 0,
                "duration_ms": duration_ms,
                "error_message": str(exc)[:1000],
            }
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/netsuite/ops")
def list_netsuite_ops(limit: int = 50):
    from app.web.dependencies import get_ops_repository, require_developer_mode

    require_developer_mode()
    return {"items": get_ops_repository().list_ns_ops(limit=limit)}


@router.post("/netsuite/ops/clear")
def clear_netsuite_ops(payload: dict):
    from app.web.dependencies import get_ops_repository, require_developer_mode

    require_developer_mode()
    if payload.get("confirm") != "DELETE":
        raise HTTPException(status_code=400, detail='Send {"confirm":"DELETE"}')
    deleted = get_ops_repository().clear_ns_ops()
    return {"cleared": True, "deleted": deleted}


@router.post("/netsuite/cases/test-create")
def netsuite_test_create(payload: dict):
    import time

    from app.config.settings import get_settings
    from app.services.netsuite_bridge import build_netsuite_client
    from app.web.dependencies import get_ops_repository, require_developer_mode

    require_developer_mode()
    if not payload.get("confirm"):
        raise HTTPException(status_code=400, detail="confirm=true required for test create")
    settings = get_settings(reload=True)
    ops = get_ops_repository()
    started = time.perf_counter()
    try:
        _conn, cases, _lookups = build_netsuite_client(settings)
        created = cases.create(payload)
        duration_ms = int((time.perf_counter() - started) * 1000)
        ops.insert_ns_op(
            {
                "operation": "case_create_test",
                "source": "ns_specs",
                "success": 1,
                "duration_ms": duration_ms,
                "response_summary": {
                    "id": created.get("id"),
                    "caseNumber": created.get("caseNumber"),
                },
            }
        )
        return {"ok": True, "case": created, "duration_ms": duration_ms}
    except Exception as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        ops.insert_ns_op(
            {
                "operation": "case_create_test",
                "source": "ns_specs",
                "success": 0,
                "duration_ms": duration_ms,
                "error_message": str(exc)[:1000],
            }
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
