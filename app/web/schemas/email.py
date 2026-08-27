"""Pydantic schemas for web API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class EmailSummary(BaseModel):
    email_id: str
    sender_name: str | None = None
    sender_email: str | None = None
    subject: str | None = None
    received_time: str | None = None
    is_read: bool = False
    has_attachments: bool = False
    processing_status: str
    mailbox: str
    folder: str
    importance: str | None = None
    ai_confidence: float | None = None
    ai_status: str | None = None
    needs_human_review: bool = False
    ai_label: str = "—"


class EmailListResponse(BaseModel):
    items: list[EmailSummary]
    total: int
    page: int
    page_size: int
    total_pages: int


class EmailDetailResponse(BaseModel):
    email_id: str
    conversation_id: str | None = None
    mailbox: str
    folder: str
    sender_name: str | None = None
    sender_email: str | None = None
    recipient: str | None = None
    cc: str | None = None
    subject: str | None = None
    received_time: str | None = None
    is_read: bool = False
    importance: str | None = None
    has_attachments: bool = False
    attachment_count: int = 0
    attachment_names: list[str] = Field(default_factory=list)
    processing_status: str
    error_message: str | None = None
    internet_message_id: str | None = None
    created_at: str
    processed_at: str
    body_html: str | None = None
    body_text: str | None = None
    display_mode: str


class EmailUpdateRequest(BaseModel):
    is_read: bool | None = None


class BulkDeleteEmailsRequest(BaseModel):
    email_ids: list[str] = Field(min_length=1)


class BulkDeleteEmailsResponse(BaseModel):
    deleted: bool
    emails_deleted: int
    analyses_deleted: int
    email_ids: list[str] = Field(default_factory=list)
    undo_expires_seconds: int = 120
    message: str


class BulkUndoDeleteEmailsRequest(BaseModel):
    email_ids: list[str] = Field(min_length=1)


class BulkUndoDeleteEmailsResponse(BaseModel):
    restored: bool
    emails_restored: int
    email_ids: list[str] = Field(default_factory=list)
    message: str


class BulkPurgeDeletedEmailsRequest(BaseModel):
    email_ids: list[str] = Field(min_length=1)


class BulkPurgeDeletedEmailsResponse(BaseModel):
    purged: bool
    emails_deleted: int
    analyses_deleted: int
    message: str


class BulkAnalyzeEmailsRequest(BaseModel):
    email_ids: list[str] = Field(min_length=1)


class BulkAnalyzeEmailsResponse(BaseModel):
    queued_count: int
    skipped_count: int
    queued_ids: list[str] = Field(default_factory=list)
    message: str


class StatsResponse(BaseModel):
    total: int
    unread: int
    today: int
    this_week: int
    with_attachments: int
    failures: int
    monitored_folder_count: int


class FilterOptionsResponse(BaseModel):
    mailboxes: list[str]
    folders: list[str]
    senders: list[str]
    importance_levels: list[str]
    processing_statuses: list[str]


class ErrorResponse(BaseModel):
    detail: str
    error: str | None = None


# --- AI Analysis Schemas ---

class AIAnalysisResponse(BaseModel):
    id: int | None = None
    email_id: str
    model: str | None = None
    prompt_version: str | None = None
    summary: str | None = None
    customer: str | None = None
    customer_email: str | None = None
    issue_description: str | None = None
    tasks_already_performed: str | None = None
    priority: str | None = None
    technician_required: bool | None = None
    location: str | None = None
    required_action: str | None = None
    category: str | None = None
    case_type: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    requested_date: str | None = None
    requested_time: str | None = None
    confidence: float | None = None
    needs_human_review: bool = False
    processing_status: str
    error_message: str | None = None
    retry_count: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    created_at: str
    updated_at: str
    missing_fields: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    routing_notes: str | None = None
    suggested_priority_reason: str | None = None
    project_name_hint: str | None = None
    customer_name_hint: str | None = None
    contact_name_hint: str | None = None
    ns_project_id: str | None = None
    ns_customer_id: str | None = None
    ns_contact_id: str | None = None
    ns_priority_id: str | None = None
    ns_case_type_id: str | None = None
    ns_category_id: str | None = None
    ns_timezone_id: str | None = None
    ready_for_netsuite: bool = False


class AIStatsResponse(BaseModel):
    analyzed: int = 0
    pending: int = 0
    failed: int = 0
    review_required: int = 0
    high_priority: int = 0
    urgent: int = 0
    technician_required: int = 0
    awaiting_analysis: int = 0


class AIQueueResponse(BaseModel):
    items: list[AIAnalysisResponse]
    total: int


class AnalyzeResponse(BaseModel):
    analysis_id: int | None
    queued: bool
    message: str


class CancelAnalysisResponse(BaseModel):
    cancelled: bool
    message: str


class AIAnalysisUpdateRequest(BaseModel):
    summary: str | None = None
    customer: str | None = None
    customer_email: str | None = None
    issue_description: str | None = None
    tasks_already_performed: str | None = None
    priority: str | None = None
    technician_required: bool | None = None
    location: str | None = None
    required_action: str | None = None
    category: str | None = None
    case_type: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    requested_date: str | None = None
    requested_time: str | None = None
    approve: bool = False


class OutlookFolderOption(BaseModel):
    mailbox: str
    folder: str
    path: str


class OutlookFoldersResponse(BaseModel):
    folders: list[OutlookFolderOption]
    error: str | None = None


class MonitoredFolderInput(BaseModel):
    mailbox: str = ""
    folder: str


class IngestionSettingsUpdateRequest(BaseModel):
    monitored_folders: list[MonitoredFolderInput]
    polling_interval_seconds: int
    initial_sync_period: str
    sqlite_db_path: str
    log_dir: str
    log_level: str = "INFO"
    web_page_size: int = 25
    web_refresh_interval_seconds: int = 0
    web_live_poll_seconds: int = 10
    email_undo_expires_seconds: int = 120
    email_confirm_delete: bool = True
    email_selection_dock: bool = True
    claude_model: str = "claude-haiku-4-5-20251001"
    ai_max_tokens: int = 2048
    ai_auto_process: bool = True
    max_ai_retries: int = 3
    ai_processing_interval: int = 30
    ai_confidence_threshold: float = 0.8
    allow_dev_tools: bool = False
    ai_price_input_usd_per_mtok: float = 1.0
    ai_price_output_usd_per_mtok: float = 5.0
    ai_spend_alert_threshold_usd: float = 10.0
    ai_spend_hard_limit_usd: float = 50.0
    ai_spend_alert_email: str = ""
    ai_spend_alert_cooldown_hours: int = 24
    ai_stuck_processing_timeout_seconds: int = 600


class IngestionSettingsSaveResponse(BaseModel):
    saved: bool
    message: str
    restarting: bool = False
    ingestion_running: bool = False
    status: str | None = None
    pid: int | None = None


class IngestionStatusResponse(BaseModel):
    running: bool
    pid: int | None = None
    status: str
    message: str


class DatabaseClearRequest(BaseModel):
    confirm: str


class DatabaseClearResponse(BaseModel):
    cleared: bool
    emails_deleted: int
    analyses_deleted: int
    message: str


class SyncNowResponse(BaseModel):
    discovered: int
    processed: int
    skipped_duplicate: int
    failed: int
    since: str | None
    initial_sync_period: str
    message: str

