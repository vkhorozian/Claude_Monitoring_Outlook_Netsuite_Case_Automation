---
name: Code Review Feasibility
overview: "Extend the Outlook Service Ticket Integration app into a reliable end-to-end pipeline: auto AI analysis (service-manager extraction), human review when uncertain (dedicated resolve UI, no guessing), NetSuite case create via the ported netsuite package, email↔case tracking, AI spend safeguards, and developer-only AI Metrics + NS Specs pages. Soft-delete + undo preserved. Flask UI is not ported."
todos:
  - id: schema-migrations
    content: Add DB migrations for AI usage events, spend counters, NetSuite ops logs, email↔case linkage, AI pause state
    status: completed
  - id: ai-prompt-v2
    content: Redesign AI prompt/schema for service-manager extraction, missing-fields, NetSuite mapping hints; wire confidence threshold from settings
    status: completed
  - id: fix-auto-queue
    content: Enable AI_AUTO_PROCESS; attach queue path to ingest; reclaim stuck processing jobs
    status: completed
  - id: ai-usage-safety
    content: Persist per-request usage/cost; configurable pricing; soft alert + hard pause limits; Settings UI
    status: completed
  - id: ai-metrics-page
    content: Add developer-only AI Metrics dashboard nav/page/API with time filters and charts (backend-gated)
    status: completed
  - id: human-resolve-ui
    content: Dedicated human-resolve page/flow for missing NetSuite IDs and ambiguous AI fields; no guessing
    status: completed
  - id: port-netsuite-pkg
    content: Port netsuite/ package into Outlook app; scrub secrets; improve lookups and required-field rules
    status: completed
  - id: netsuite-bridge
    content: Map approved/high-confidence analysis → resolve IDs → create case with idempotency; persist linkage + status
    status: completed
  - id: ns-specs-page
    content: Dev-only NS Specs page + NetSuite ops logging; connection/lookup/create tests; clear logs with confirmation
    status: completed
  - id: email-detail-ns
    content: Show NetSuite case number/status/linkage on email detail; support duplicate-safe retries
    status: completed
  - id: review-fixes
    content: Preserve soft-delete+undo; cancel AI on soft-delete; null-confidence→review; threshold bands; sanitizer; stats
    status: completed
  - id: reply-prep
    content: Store reply idempotency fields; implement Outlook COM thread reply with case number after successful create
    status: completed
  - id: tests-docs
    content: Tests for auto-queue, reclaim, usage/spend pause, NetSuite bridge idempotency, dev route guards; update docs
    status: in_progress
isProject: false
---

# Code review + extended implementation plan

## Verdict (unchanged)

**Yes — this can be done.** The Outlook app already covers ingest → AI → summary → confidence/human queue. The Flask NetSuite spike already creates sandbox cases and returns `caseNumber`. This plan extends that foundation with reliability, observability, AI spend safety, NetSuite diagnostics, and email↔case tracking.

**Product shell:** [Outlook Service Ticket Integration](Outlook Service Ticket Integration) (FastAPI UI).  
**Port into it:** only the [`netsuite/`](Netsuite Sandbox Case Connection Test/netsuite) Python package.  
**Do not port:** Flask app/UI as a separate product.

---

## Original review findings (retained)

### High

1. **`AI_AUTO_PROCESS` never arms** — ingest checks `_ai_worker`, but [`create_ingestion_service`](Outlook Service Ticket Integration/app/services/ingestion_service.py) never attaches one.
2. **No NetSuite in product app** — create/lookups only in the Flask spike.
3. **No outbound reply** — thread IDs stored; send not implemented.
4. **Secrets in NetSuite spike artifacts** — scrub; rotate if exposed; placeholders only in examples.
5. **Unauthenticated local APIs** — keep bound to `127.0.0.1`; gate destructive/dev routes with Developer Mode.

### Medium

6. Soft-delete vs `exists()` blocks re-ingest forever.
7. Null confidence can still become `completed`.
8. Prompt hardcodes `0.8` vs configurable `AI_CONFIDENCE_THRESHOLD`.
9. Stuck `processing` rows if worker dies.
10. NetSuite lookups via `DISTINCT` on cases are incomplete on cold sandbox.
11. Create field rules inconsistent (UI vs API).
12. No automated tests in NetSuite spike (add after port).

### Low

13. Confidence badge bands hardcoded in templates.
14. HTML sanitizer allows `data:` URIs.
15. AI stats count all analysis rows including retries.

**All of the above are in scope to fix** as part of this implementation (see “Review fixes”).

---

## Locked product decisions (from your guidance)

| Topic | Decision |
|-------|----------|
| UI | Keep Outlook website; no Flask UI |
| NetSuite code | Port `netsuite/` package architecture as-is where practical |
| AI auto | `AI_AUTO_PROCESS=true` going forward; ingest must queue new mail |
| AI behavior | Service-manager extraction; **no guessing**; flag missing/ambiguous; preserve human review |
| NetSuite push | Only when confidence passes **or** human approves **and** required NetSuite IDs are resolved — never invent IDs |
| ID resolution | AI supplies match hints + `missing_fields`; **never invent IDs**. If anything required is missing/ambiguous → dedicated **Resolve** UI (focused page for that one email) where a human picks project/customer/contact/etc. Unique exact lookup may auto-bind only when unambiguous; otherwise human. |
| Soft-delete | **Keep** existing soft-delete + undo toast + purge pattern. Do not break undo. Fix side effects (cancel pending AI on soft-delete; after hard purge, same mail may re-ingest). |
| Tracking | Durable email/thread ↔ NetSuite case relationship before/with reply |
| Reply | Build Outlook COM reply after successful case create; idempotent (no duplicate cases/replies) |
| Dev pages | **AI Metrics**, **NS Specs**, Sandbox, DB/debug tools — only when Developer Mode on; **backend-enforced** |
| Spend safety | Soft alert threshold + hard pause limit; resume requires intentional UI action |

---

## Target architecture

```mermaid
flowchart TD
  outlook[Outlook Desktop]
  ingest[Ingest process]
  db[(SQLite)]
  ai[AI worker]
  safety{Spend hard limit or paused?}
  review{confidence OK and IDs resolvable?}
  human[Human review UI]
  ns[NetSuite CaseService]
  link[Persist email_case linkage]
  reply[Outlook COM reply]
  metrics[AI Metrics page]
  nsSpecs[NS Specs page]

  outlook --> ingest --> db
  ingest -->|AI_AUTO_PROCESS| ai
  ai --> safety
  safety -->|paused| hold[Queue held visible in UI]
  safety -->|ok| review
  review -->|no| human --> review
  review -->|yes| ns --> link --> reply
  ai --> metrics
  ns --> nsSpecs
  db --> web[Outlook Web UI]
```

Processes remain three launchers sharing one DB (`start.bat`, `start_web.bat`, `start_ai_worker.bat`), plus NetSuite calls from the web app (and optionally a small sync helper invoked on approve / high-confidence completion).

---

## Schema changes

New migration(s) under `app/database/migrations/` (e.g. `004_netsuite_ai_ops.sql`), applied via existing migration runner / `_ensure_*` patterns in [`connection.py`](Outlook Service Ticket Integration/app/database/connection.py).

### 1. `email_netsuite_cases` (canonical email/thread ↔ case link)

One logical case per originating email (and optionally keyed by `conversation_id` for thread visibility).

| Column | Purpose |
|--------|---------|
| `id` | PK |
| `email_id` | FK to `emails` — which email created/triggered the case |
| `conversation_id` | Outlook thread id (denormalized for lookups) |
| `entry_id` / `internet_message_id` | Snapshot of Outlook identifiers at create time |
| `netsuite_internal_id` | NetSuite record internal id |
| `netsuite_case_number` | Human case number |
| `status` | `pending` / `creating` / `created` / `failed` / `skipped` |
| `idempotency_key` | Unique — e.g. `email_id` or hash — prevents duplicate creates |
| `last_error` | Last API/validation error (no secrets) |
| `request_payload_redacted` | Optional JSON of mapped fields sent (IDs/titles only) |
| `created_at` / `updated_at` | Timestamps |
| `reply_status` | `not_started` / `sent` / `failed` / `skipped` |
| `reply_idempotency_key` / `reply_sent_at` / `reply_error` | Duplicate-safe reply tracking |

Unique constraints: `idempotency_key`; unique `(email_id)` where status in created/creating as appropriate.

### 2. Extend `ai_analysis` (or parallel columns)

Add structured fields for service-manager output (nullable until prompt v2):

- `missing_fields` (JSON array)
- `ambiguities` (JSON text/array)
- `routing_notes` (text)
- `suggested_priority_reason` (text)
- NetSuite mapping hints: `project_name_hint`, `customer_name_hint`, `contact_name_hint`, plus resolved ID columns once bound: `ns_project_id`, `ns_customer_id`, `ns_contact_id`, `ns_priority_id`, `ns_case_type_id`, `ns_category_id`, `ns_timezone_id`
- `ready_for_netsuite` (bool) — true only when required IDs present
- Keep existing extraction columns; evolve prompt version to `2.0`

### 3. `ai_usage_events` (per API call — source of truth for metrics/spend)

| Column | Purpose |
|--------|---------|
| `id` | PK |
| `created_at` | Timestamp |
| `email_id` | Request being processed |
| `analysis_id` | FK to `ai_analysis` when applicable |
| `model` | Actual model string used |
| `prompt_version` | Prompt version |
| `input_tokens` / `output_tokens` / `total_tokens` | From provider usage |
| `estimated_cost_usd` | Computed from configurable pricing for that model |
| `status` | `success` / `error` / `cancelled` |
| `retry_count` | Attempt number for that analysis |
| `error_message` | Truncated, no secrets |
| `duration_ms` | Processing duration |
| `counted_toward_spend` | Bool — **only successful billable calls** (or every API call that Anthropic bills — document choice; default: every API response that returns usage, including failed parses after a successful HTTP call) |

**Counting rule (explicit):** Record one row per Anthropic API round-trip that returns usage. Retries create separate rows (real spend). Dashboard “requests” can show both API calls and unique emails processed — labels must distinguish them. Session counters must not double-count the same row.

### 4. `ai_spend_state` (single-row or keyed counters)

- `period_start`, `cumulative_tokens`, `cumulative_cost_usd`
- `alert_threshold_usd`, `hard_limit_usd` (mirrored from settings for worker visibility)
- `alert_sent_at`, `alert_period_key` — dedupe alerts (e.g. one alert per threshold crossing per calendar day / until reset)
- `ai_paused` (bool), `pause_reason`, `paused_at`, `paused_by` (`system_hard_limit` / `user`)

### 5. `netsuite_ops_log` (NS Specs + background ops)

| Column | Purpose |
|--------|---------|
| `id`, `created_at` | |
| `operation` | `connection_test`, `lookup_*`, `case_create`, `case_get`, … |
| `source` | `ns_specs` / `bridge` / `worker` |
| `email_id` | Optional link |
| `success` | Bool |
| `http_status` / `duration_ms` | |
| `request_summary` | Redacted JSON (ids, record types — **never** tokens/secrets) |
| `response_summary` | Redacted (case number, ids, error codes) |
| `error_message` | Safe error text |

### 6. Settings / env additions (persisted via existing Settings service + `.env`)

- `AI_AUTO_PROCESS=true` (default going forward)
- `AI_CONFIDENCE_THRESHOLD` (already exists — wire into prompt + badges)
- `AI_MODEL_PRICING_JSON` or per-model `AI_PRICE_INPUT_USD_PER_MTOK` / `AI_PRICE_OUTPUT_USD_PER_MTOK` (+ optional map by model id)
- `AI_SPEND_ALERT_THRESHOLD_USD`
- `AI_SPEND_HARD_LIMIT_USD`
- `AI_SPEND_ALERT_EMAIL`
- `AI_SPEND_ALERT_COOLDOWN_HOURS` (default 24)
- `AI_STUCK_PROCESSING_TIMEOUT_SECONDS`
- `NETSUITE_*` (account + TBA — never logged/displayed)
- `NETSUITE_REQUIRED_FIELDS` policy: require `projectId` + `timeZoneId` + `title` for create; customer/contact/priority/case type required when the Resolve UI or unambiguous lookup has bound them — if still missing after AI, **human Resolve page** before create (never guess)

Developer Mode continues to use `ALLOW_DEV_TOOLS` (rename label in UI to “Developer Mode” without breaking the env key, or add alias `DEVELOPER_MODE` → same flag).

---

## AI extraction and intelligence

### Prompt redesign (`app/ai/prompt.py` → version `2.0`)

Role: **service manager reviewing an inbound support request**, not a summarizer.

Instruct the model to:

- Classify, prioritize, and route
- Extract everything needed for NetSuite mapping (names, emails, phones, site, project/job references, urgency signals)
- Return **`missing_fields`** and **`ambiguities`** explicitly
- Prefer `null` + missing-field entries over guesses
- Set `needs_human_review` true when confidence &lt; configured threshold **or** any required mapping field is missing/ambiguous
- Inject the live `AI_CONFIDENCE_THRESHOLD` into the system prompt (no hardcoding `0.8`)

Structured output expands existing schema with mapping hints + missing/ambiguity arrays + routing notes. Validator updates:

- Missing `confidence` → treat as review_required
- `needs_human_review` forced true if confidence &lt; threshold or required fields null
- Warnings vs hard-fail: invalid JSON still retries; semantically incomplete but valid JSON → `review_required`, not silent `completed`

### Worker changes ([`app/ai/worker.py`](Outlook Service Ticket Integration/app/ai/worker.py))

- Write `ai_usage_events` on every API call with real model + configurable pricing
- Replace hardcoded Haiku rates with settings-driven pricing; document in Settings / `.env.example`
- On success path: if high confidence **and** `ready_for_netsuite`, enqueue NetSuite create (or call bridge service); else `review_required`
- Respect `ai_paused` — do not claim new jobs while paused; log and surface in UI
- **Reclaim stuck jobs:** on startup and periodically, reset `processing` older than `AI_STUCK_PROCESSING_TIMEOUT_SECONDS` back to `pending` (increment retry / record event)

### Auto-process wiring

In [`create_ingestion_service`](Outlook Service Ticket Integration/app/services/ingestion_service.py) / [`main.py`](Outlook Service Ticket Integration/app/main.py):

- Construct repository-backed queue helper (lightweight `AIWorker.queue_email` or shared `AnalysisQueue`) and attach to ingest so `AI_AUTO_PROCESS=true` actually queues
- Default `.env.example` / settings to `AI_AUTO_PROCESS=true`
- Safeguard: if queue fails, log error; do not fail the email insert

---

## NetSuite integration

### Port

- Copy [`Netsuite Sandbox Case Connection Test/netsuite/`](Netsuite Sandbox Case Connection Test/netsuite) → `Outlook Service Ticket Integration/app/netsuite/` (or top-level `netsuite/` package with clean imports)
- Keep `connection.py`, `cases.py`, `lookups.py` architecture
- Wire credentials via existing settings/env loader
- **Scrub** secrets from any copied examples; use placeholders only
- Improve lookups beyond `DISTINCT` from cases where feasible (SuiteQL against project/customer/contact lists already partially present in lookups — prefer entity queries; document residual gaps)
- Unify required-field policy in `CaseService.create` + bridge validation
- Redact errors before storing/showing (no TBA material)

### Bridge service (new) — e.g. `app/services/netsuite_bridge.py`

1. Load latest approved/completed analysis for `email_id`
2. Resolve NetSuite IDs (hints → lookup; ambiguous/0 matches → leave unresolved)
3. If unresolved required IDs → status `skipped`/`failed` with clear reason; keep human review
4. Insert/upsert `email_netsuite_cases` with `idempotency_key`; if already `created`, return existing (no second POST)
5. Call `CaseService.create`; persist `netsuite_internal_id`, `netsuite_case_number`, status
6. Log to `netsuite_ops_log`
7. On success → trigger reply path (idempotent)

Triggers:

- Human **Approve** on email detail (after optional ID picks)
- Auto after AI `completed` + `ready_for_netsuite` + not paused

### Email detail UI

- Show NetSuite status, case number, internal id, last error, “Create/Retry” when failed and allowed
- Selectors for unresolved project/customer/contact when in review (powered by lookup APIs)
- Visible relationship: email ↔ conversation ↔ case number

---

## Outlook reply (completes review finding #3)

- New helper on Outlook COM provider: reply to message by `entry_id` / conversation, body like “Your service request has been received. Your case number is {caseNumber}.”
- Set `reply_status=sent` + idempotency; retries must not send twice
- Failures recorded on `email_netsuite_cases` and visible on detail + NS Specs ops log
- Alert emails for spend (below) can reuse the same COM send-mail utility to a configured address (not a thread reply)

---

## NS Specs page (Developer Mode only)

- Nav item **NS Specs** in [`base.html`](Outlook Service Ticket Integration/app/web/templates/base.html) — `{% if settings.allow_dev_tools %}`
- Page route + API routes call `_require_dev_tools()` (same pattern as clear DB / sync-now)
- Capabilities:
  - Connection/auth status (success/fail, account id **masked**, sandbox label, latency)
  - Test lookups (projects/customers/contacts/options)
  - Test case create (explicit, confirmed)
  - Recent `netsuite_ops_log` table with filters
  - Clear diagnostic logs: confirm pattern matching existing delete (`confirm` token / `window.confirm`) — deletes **only** `netsuite_ops_log` (and optionally NS Specs test artifacts), **never** `email_netsuite_cases` / emails / analyses unless user uses the separate full DB clear
- No credentials, tokens, or secrets in UI or log payloads

---

## AI safety, spending, and alerts

### Guardrails section on Settings

- Model pricing (documented as estimates, not invoices)
- Soft alert threshold + alert email
- Hard spend limit (auto-pause AI)
- Cooldown / “alert already sent for this period”
- Manual **Pause AI** / **Resume AI** (resume requires intentional click; when system-paused, banner everywhere)

### Behavior

1. After each usage event, update `ai_spend_state`
2. If cumulative ≥ alert threshold and cooldown allows → send one alert email via Outlook COM (or fail loudly if Outlook unavailable — record in log; do not spam)
3. If cumulative ≥ hard limit → set `ai_paused=true`, reason `system_hard_limit`; worker stops claiming; UI banner “AI processing paused — spending limit”
4. Resume clears pause only via Settings action (optionally reset period counters as a separate explicit action)

Alert body includes: estimated spend, threshold, tokens, models, period, top contributing email counts (ids only — **no email bodies**).

### AI Metrics dashboard (**Developer Mode only**)

- New nav **AI Metrics** — visible only when Developer Mode (`ALLOW_DEV_TOOLS`) is on
- Page + all metrics APIs backend-gated with `require_developer_mode()` → 403 when off
- Time filters: today / 7d / 30d / all
- Metrics: totals, success/fail/retries, tokens, cost, by model, over time, averages, duration, error rates, auto-process queue activity
- Charts via lightweight client library (e.g. Chart.js vendored or CDN) — vanilla JS stack
- Label all money as **Estimated (not billing)**
- No email bodies/credentials on this page
- Spend **pause banner** and Settings guardrail controls remain available outside Developer Mode so operators can see/stop runaway spend without opening Metrics

---

### Human Resolve UI (no guessing)

When AI lacks confidence **or** required NetSuite IDs cannot be resolved unambiguously:

- Keep list/detail `review_required` flow
- Add a dedicated **Resolve** page (e.g. `/emails/{id}/resolve`) opened for **one email / one purpose**: fill missing fields and pick NetSuite project, customer, contact, priority, case type, etc. via lookup search
- No auto-create until the human confirms on that page (or Approve on detail after IDs are complete)
- UI clearly lists `missing_fields` / `ambiguities` from AI — human supplies values; system does not invent them

---

## Developer Mode and database lifecycle

- Nav hide for: **AI Metrics**, **NS Specs**, **Sandbox** (existing), any new debug/DB tools — when Developer Mode false
- Backend: every corresponding route uses `require_developer_mode()` → 403
- Structure so a future admin permission can replace the flag
- Clear DB (`clear_all_testing_data`): extend to wipe usage events + ops logs + spend state **with explicit confirm**; **document** that full clear also removes email↔case links (testing only)
- Separate “Clear AI usage logs” / “Clear NetSuite diagnostic logs” actions that **preserve** emails, analyses, and `email_netsuite_cases`

---

## Review fixes checklist (explicit)

| Finding | Fix |
|---------|-----|
| Auto-queue | Attach queue to ingest; default auto on |
| Stuck processing | Timeout reclaim |
| Null confidence | Force `review_required` |
| Prompt threshold | Inject settings value |
| Soft-delete + undo | **Preserve** soft-delete, undo toast, confirm, and purge. On soft-delete: cancel pending/processing AI jobs. While soft-deleted, do not create a second row for the same `email_id` (undo must restore the same record). After hard purge, re-ingest of that Outlook message is allowed. |
| UI confidence bands | Drive from `AI_CONFIDENCE_THRESHOLD` |
| Sanitizer `data:` | Disallow `data:` on links/images |
| Stats inflation | Latest-per-email or usage_events-based stats |
| Lookup completeness | Prefer entity SuiteQL; document gaps on NS Specs |
| Required NS fields | Single policy in bridge + CaseService |
| Secrets | Placeholders only; never log |
| Tests | Cover above + bridge idempotency + spend pause |

---

## New / touched surfaces (summary)

| Area | Items |
|------|--------|
| Packages | `app/netsuite/*` (ported) |
| Services | `netsuite_bridge`, `ai_usage_service`, `ai_spend_service`, `outlook_send` (reply + alert) |
| Migrations | `004_*.sql` (+ ensure helpers) |
| Routes/pages | `/ai-metrics`, `/ns-specs`, `/emails/{id}/resolve`; APIs for metrics, spend, NS ops, bridge retry |
| Templates/JS | metrics charts, NS Specs console, Resolve page, settings guardrails, email detail NS panel, pause banner |
| Config | pricing, spend thresholds, alert email, stuck timeout, NETSUITE_* |
| Tests | worker reclaim, auto-queue, validator/prompt v2, spend pause, bridge idempotency, dev guards |

---

## Out of scope / deferred (explicit)

- Full multi-user admin/RBAC (structure only via `require_developer_mode`)
- Microsoft Graph provider (stay on Desktop COM)
- Porting Flask static UI
- Treating estimated spend as official Anthropic invoices

---

## Implementation order

1. Schema + settings keys + Developer Mode labeling/guards  
2. AI usage events + pricing + spend state + pause/alert  
3. Prompt v2 + validator + stuck reclaim + auto-queue fix  
4. Dev-only AI Metrics page  
5. Human Resolve page (missing fields / NetSuite ID picks)  
6. Port `netsuite/` + ops log + NS Specs page  
7. Bridge + email detail linkage + idempotent create  
8. Outlook reply + spend alert send  
9. Soft-delete/undo side-effect fixes + remaining review fixes + tests + docs

Priority throughout: **explicit failure states, no guessing, no silent duplicate side effects, no credential leakage.**
