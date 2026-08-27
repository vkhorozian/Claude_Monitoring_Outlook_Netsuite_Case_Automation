-- Performance indexes for common UI filters
CREATE INDEX IF NOT EXISTS idx_emails_is_read ON emails(is_read);
CREATE INDEX IF NOT EXISTS idx_emails_mailbox ON emails(mailbox);
CREATE INDEX IF NOT EXISTS idx_emails_folder ON emails(folder);
CREATE INDEX IF NOT EXISTS idx_emails_sender_email ON emails(sender_email);
CREATE INDEX IF NOT EXISTS idx_emails_has_attachments ON emails(has_attachments);

-- Phase 3 AI prep: separate table, not queried by Phase 2 UI
CREATE TABLE IF NOT EXISTS email_analysis (
    email_id TEXT PRIMARY KEY REFERENCES emails(email_id),
    ai_summary TEXT,
    ai_category TEXT,
    ai_priority TEXT,
    ai_customer TEXT,
    ai_issue TEXT,
    ai_recommended_action TEXT,
    ai_confidence REAL,
    ai_processed_at TEXT,
    ai_processing_status TEXT
);
