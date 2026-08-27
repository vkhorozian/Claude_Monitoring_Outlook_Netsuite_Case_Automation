# Current flow — how this app works today

This document describes the **current** architecture: what each process does, how email → DB → UI → AI connect, and whether that setup is good enough for now.

## The three processes

Everything shares one SQLite database: `data/emails.db`.

| Launcher | Role |
|----------|------|
| `start.bat` | Outlook ingest — polls monitored folders, stores emails |
| `start_web.bat` | Local web UI (FastAPI) — browse, detail, settings, AI review |
| `start_ai_worker.bat` | Claude queue worker — analyzes queued emails |

Ingest and the web UI never talk to each other directly; the AI worker never talks to Outlook. They only share the database.

## Overall system

```mermaid
flowchart LR
  outlook[Outlook Desktop]
  ingest[Ingest process]
  db[(SQLite emails.db)]
  web[Web UI]
  aiWorker[AI worker]
  claude[Claude API]
  outlook --> ingest --> db
  web --> db
  aiWorker --> db
  aiWorker --> claude
```

## Email ingest path

```mermaid
flowchart TD
  outlook[Outlook Desktop COM]
  provider[Email provider]
  parser[Email parser]
  normalized[NormalizedEmail]
  repo[Repository insert]
  db[(emails table)]
  autoQueue{AI_AUTO_PROCESS?}
  queue[Queue ai_analysis row]

  outlook --> provider --> parser --> normalized --> repo
  repo -->|"dedupe by email_id"| db
  db --> autoQueue
  autoQueue -->|true| queue
  autoQueue -->|false| done[Stored only]
```

- Stable `email_id` from store + entry IDs prevents duplicates.
- Outlook `conversation_id` is stored on each row when available (used later for the timeline).
- Turning on auto-analyze only **queues each new email independently**; it does not build a thread narrative.

## AI analysis (per email)

```mermaid
flowchart TD
  queue[ai_analysis pending]
  worker[AI worker picks job]
  prompt[Prompt: this email only]
  claude[Claude API]
  json[JSON fields including summary]
  store[Store on that email_id]
  ui[Detail page / list AI labels]

  queue --> worker --> prompt --> claude --> json --> store --> ui
```

**Important:** one analysis ≈ **one email**, not one conversation. The `summary` field describes that message’s content, not the whole thread’s history.

Manual “Analyze” from the UI uses the same queue path.

## Conversation timeline (current)

```mermaid
flowchart TD
  detail[Email detail page]
  cid[Read conversation_id]
  list[List siblings by received_time ASC]
  panel[Conversation panel]
  links[Links to other emails]
  note[No conversation id note]

  detail --> cid
  cid -->|present| list --> panel --> links
  cid -->|missing| note
```

- Shows related ingested messages that share the same Outlook `conversation_id`.
- Marks the current message; others link to `/emails/{id}`.
- **No AI merge** — replies are not re-analyzed together, and Claude does not yet receive prior thread bodies for a rollup.

## Experimental AI extensions (optional)

Enabled with `AI_EXTENSIONS_ENABLED=true` (separate from core `app/ai/`).

```mermaid
flowchart TD
  analysis[Analysis completes]
  ext{Extensions enabled?}
  caseFile[Append case file]
  disk["data/ai-extensions/case-files/"]
  ui[Main UI]

  analysis --> ext
  ext -->|yes| caseFile --> disk
  ext -->|no| skip[Skip]
  disk -.->|"not shown today"| ui
```

- Case files are append-only text timelines keyed by `conversation_id` (or `email_id` if none).
- Useful as a sketch of thread history; **not** first-class DB data and **not** shown on the email detail page yet.

## Is the current setup good enough?

**Phase 4 extends this pipeline** (see [`implementation-plan-phase4.md`](implementation-plan-phase4.md)):

| Area | Status |
|------|--------|
| Ingest + dedupe + soft-delete/undo | Solid |
| Per-email AI (prompt v2, auto-queue) | Solid — `AI_AUTO_PROCESS` wired via ingest queue |
| Human Resolve page for NetSuite IDs | Shipped |
| NetSuite case create + email↔case link | Shipped (`app/netsuite`, bridge) |
| Outlook reply with case number | Shipped (idempotent) |
| AI spend safeguards + Metrics / NS Specs | Shipped (Developer Mode) |

When you do add a thread brief later: prefer **one living conversation-level summary** (DB + UI), updated as new messages are analyzed — not a second full analysis blob per email, and not only the latest email’s own `summary`.

## Related docs

- Phase 4 plan: [`implementation-plan-phase4.md`](implementation-plan-phase4.md)
- Project spec: [`PROJECT_SPEC.md`](../PROJECT_SPEC.md)
- Deferred LAN terminal dashboard plan: [`.cursor/plans-later/lan_terminal_dashboard.md`](../.cursor/plans-later/lan_terminal_dashboard.md)
- Experimental extensions: [`app/ai_extensions/README.md`](../app/ai_extensions/README.md)
