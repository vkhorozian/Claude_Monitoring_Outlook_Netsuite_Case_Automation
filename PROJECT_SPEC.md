# Outlook Service Ticket Integration — Project Specification

## Overview

A Windows 11 Python application that monitors Outlook emails, stores structured information in SQLite, and provides a local web interface for review. Future phases will use Claude AI to understand service-ticket emails and optionally create tickets in other systems.

## Technology Stack

| Layer | Technology | Phase |
|-------|-----------|-------|
| Language | Python 3.11+ | 1 |
| Email source | Outlook Desktop (COM) → Microsoft Graph (future) | 1 / later |
| Data processing | Pandas | 1 |
| Database | SQLite | 1 |
| Web API | FastAPI | 2 |
| Frontend | HTML/CSS/JavaScript (Jinja2 templates) | 2 |
| AI | Claude API | 3 |
| Integrations | Zapier, NetSuite (optional) | later |

## Architecture

```
Outlook Desktop
    ↓
Email Provider (abstraction)
    ↓
Email Parser
    ↓
Normalized Email Object
    ↓
Pandas DataFrame (processing layer)
    ↓
SQLite Database (persistent storage)
    ↓
FastAPI + Jinja2 web application (Phase 2)
```

Ingestion and the web application are separate processes sharing the same SQLite database.

### Design Principles

- **Provider abstraction** — Outlook-specific code is isolated; Microsoft Graph can be added later
- **Repository pattern** — database access is centralized, not scattered
- **Configuration over hardcoding** — all settings via `.env`
- **Fail-safe processing** — one bad email does not crash the monitoring loop
- **Duplicate prevention** — stable email IDs with pre-insert existence checks
- **Extensible schema** — `email_analysis` table is ready for Phase 3 AI fields
- **Separation of concerns** — UI never talks to Outlook; routes never run SQL

## Phase Breakdown

### Phase 1: Email Ingestion and Storage (COMPLETE)

**Goal:** Build a reliable email ingestion engine.

**Delivered:**
- Outlook Desktop COM integration via pywin32
- Provider abstraction (`EmailProvider` ABC)
- Email parsing and normalization
- SQLite storage with repository layer
- Pandas DataFrame processing
- Configurable initial sync (7d/30d/90d/all)
- Polling-based continuous monitoring
- Duplicate prevention via SHA-256 email IDs
- Rotating file logging
- Unit tests for all non-Outlook components

**Email fields captured:**
`email_id`, `conversation_id`, `mailbox`, `folder`, `sender_name`, `sender_email`, `recipient`, `cc`, `subject`, `received_time`, `body_text`, `body_html`, `has_attachments`, `attachment_count`, `attachment_names`, `is_read`, `importance`, `created_at`, `processed_at`, `processing_status`

**Additional fields:**
`entry_id`, `store_id`, `internet_message_id`, `error_message`

### Phase 2: Local Web Application (CURRENT)

**Goal:** Turn the Phase 1 database into a useful local application.

**Delivered:**
- FastAPI application with Jinja2 templates
- Dashboard statistics and recent emails
- Paginated email list with search and filters
- Email detail view with sanitized HTML rendering
- Attachment metadata display
- REST API for list/search/detail/stats/status updates
- Database-only read/unread updates (does not write back to Outlook)
- Tests for API, search, filtering, pagination, stats, and HTML sanitization

Claude/AI is **not** implemented in Phase 2.

### Phase 3: AI Analysis (PLANNED)

- Claude API integration for email classification and extraction
- Store results in `email_analysis`
- Display AI summary, category, priority, and recommended action in the UI

### Later: Integrations and Automation

- Optional Zapier integration
- NetSuite ticket creation
- Automatic email responses
- Windows Service wrapper for background operation

## Configuration Reference

| Setting | Default | Description |
|---------|---------|-------------|
| `MONITORED_FOLDERS` | `[{"mailbox":"","folder":"Inbox"}]` | JSON array of mailbox/folder pairs |
| `POLLING_INTERVAL_SECONDS` | `60` | Poll interval in seconds |
| `INITIAL_SYNC_PERIOD` | `7d` | Initial sync: `7d`, `30d`, `90d`, `all` |
| `SQLITE_DB_PATH` | `data/emails.db` | SQLite database path |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `LOG_DIR` | `logs` | Log file directory |
| `WEB_HOST` | `127.0.0.1` | Web bind address |
| `WEB_PORT` | `8000` | Web server port |
| `WEB_PAGE_SIZE` | `25` | Email list page size |
| `WEB_REFRESH_INTERVAL_SECONDS` | `0` | Dashboard auto-refresh; 0 disables |

## Database Schema

Table: `emails`

Primary key: `email_id` (SHA-256 of store_id + entry_id)

Indexes: `received_time`, `processing_status`, `internet_message_id`, `is_read`, `mailbox`, `folder`, `sender_email`, `has_attachments`

Table: `email_analysis` (created in Phase 2, unused until Phase 3)

Primary key: `email_id` (foreign key to `emails`)

Columns: `ai_summary`, `ai_category`, `ai_priority`, `ai_customer`, `ai_issue`, `ai_recommended_action`, `ai_confidence`, `ai_processed_at`, `ai_processing_status`

## Testing Strategy

- **Unit tests:** Models, parser, repository, DataFrame processor, duplicate detection, malformed email handling, settings, query builder
- **Web tests:** API endpoints, search, filtering, pagination, statistics, HTML sanitization, invalid IDs
- **Integration tests:** Manual Outlook smoke test (requires running Outlook)
- **No Outlook in CI:** Provider abstraction allows all core logic to be tested without Outlook

## Security

- No credentials hardcoded in source
- `.env` file gitignored
- Outlook authentication handled by the local Outlook session (no stored passwords)
- Web app binds to `127.0.0.1` by default
- Email HTML is sanitized with bleach before display
- Settings page does not expose secrets
- Claude/API credentials deferred to Phase 3

## Out of Scope (All Phases)

- Redis, Celery, Docker, PostgreSQL, message queues, microservices (unless proven necessary later)
