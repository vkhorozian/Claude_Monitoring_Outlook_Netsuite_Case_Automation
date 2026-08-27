-- Live update signal table: single-row counter incremented on new email
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    new_email_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
INSERT OR IGNORE INTO events (id, new_email_count) VALUES (1, 0);

-- Drop the under-specified Phase 2 prep table and replace with full schema
DROP TABLE IF EXISTS email_analysis;

-- Full AI analysis table: one row per analysis run per email
CREATE TABLE IF NOT EXISTS ai_analysis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_id TEXT NOT NULL REFERENCES emails(email_id),
    model TEXT,
    prompt_version TEXT,
    summary TEXT,
    customer TEXT,
    customer_email TEXT,
    issue_description TEXT,
    priority TEXT,
    technician_required INTEGER,
    location TEXT,
    required_action TEXT,
    category TEXT,
    case_type TEXT,
    contact_name TEXT,
    contact_phone TEXT,
    requested_date TEXT,
    requested_time TEXT,
    tasks_already_performed TEXT,
    confidence REAL,
    needs_human_review INTEGER NOT NULL DEFAULT 0,
    processing_status TEXT NOT NULL DEFAULT 'pending',
    error_message TEXT,
    retry_count INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER,
    output_tokens INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_email_id ON ai_analysis(email_id);
CREATE INDEX IF NOT EXISTS idx_ai_analysis_processing_status ON ai_analysis(processing_status);
CREATE INDEX IF NOT EXISTS idx_ai_analysis_priority ON ai_analysis(priority);
CREATE INDEX IF NOT EXISTS idx_ai_analysis_needs_human_review ON ai_analysis(needs_human_review);
