-- Phase 4: NetSuite linkage, AI usage/spend tracking, NetSuite ops diagnostics

CREATE TABLE IF NOT EXISTS email_netsuite_cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_id TEXT NOT NULL REFERENCES emails(email_id),
    conversation_id TEXT,
    entry_id TEXT,
    internet_message_id TEXT,
    netsuite_internal_id TEXT,
    netsuite_case_number TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    idempotency_key TEXT NOT NULL UNIQUE,
    last_error TEXT,
    request_payload_redacted TEXT,
    reply_status TEXT NOT NULL DEFAULT 'not_started',
    reply_idempotency_key TEXT,
    reply_sent_at TEXT,
    reply_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_enc_email_id ON email_netsuite_cases(email_id);
CREATE INDEX IF NOT EXISTS idx_enc_conversation_id ON email_netsuite_cases(conversation_id);
CREATE INDEX IF NOT EXISTS idx_enc_status ON email_netsuite_cases(status);
CREATE INDEX IF NOT EXISTS idx_enc_case_number ON email_netsuite_cases(netsuite_case_number);

CREATE TABLE IF NOT EXISTS ai_usage_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    email_id TEXT,
    analysis_id INTEGER,
    model TEXT,
    prompt_version TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_tokens INTEGER,
    estimated_cost_usd REAL,
    status TEXT NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    duration_ms INTEGER,
    counted_toward_spend INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_ai_usage_created_at ON ai_usage_events(created_at);
CREATE INDEX IF NOT EXISTS idx_ai_usage_email_id ON ai_usage_events(email_id);
CREATE INDEX IF NOT EXISTS idx_ai_usage_model ON ai_usage_events(model);
CREATE INDEX IF NOT EXISTS idx_ai_usage_status ON ai_usage_events(status);

CREATE TABLE IF NOT EXISTS ai_spend_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    period_start TEXT NOT NULL,
    cumulative_tokens INTEGER NOT NULL DEFAULT 0,
    cumulative_cost_usd REAL NOT NULL DEFAULT 0,
    alert_sent_at TEXT,
    alert_period_key TEXT,
    ai_paused INTEGER NOT NULL DEFAULT 0,
    pause_reason TEXT,
    paused_at TEXT,
    paused_by TEXT,
    updated_at TEXT NOT NULL
);

INSERT OR IGNORE INTO ai_spend_state (id, period_start, updated_at)
VALUES (1, datetime('now'), datetime('now'));

CREATE TABLE IF NOT EXISTS netsuite_ops_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    operation TEXT NOT NULL,
    source TEXT NOT NULL,
    email_id TEXT,
    success INTEGER NOT NULL DEFAULT 0,
    http_status INTEGER,
    duration_ms INTEGER,
    request_summary TEXT,
    response_summary TEXT,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_ns_ops_created_at ON netsuite_ops_log(created_at);
CREATE INDEX IF NOT EXISTS idx_ns_ops_operation ON netsuite_ops_log(operation);
CREATE INDEX IF NOT EXISTS idx_ns_ops_email_id ON netsuite_ops_log(email_id);
