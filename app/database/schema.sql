CREATE TABLE IF NOT EXISTS emails (
    email_id TEXT PRIMARY KEY,
    conversation_id TEXT,
    mailbox TEXT NOT NULL,
    folder TEXT NOT NULL,
    sender_name TEXT,
    sender_email TEXT,
    recipient TEXT,
    cc TEXT,
    subject TEXT,
    received_time TEXT,
    body_text TEXT,
    body_html TEXT,
    has_attachments INTEGER NOT NULL DEFAULT 0,
    attachment_count INTEGER NOT NULL DEFAULT 0,
    attachment_names TEXT NOT NULL DEFAULT '[]',
    is_read INTEGER NOT NULL DEFAULT 0,
    importance TEXT,
    created_at TEXT NOT NULL,
    processed_at TEXT NOT NULL,
    processing_status TEXT NOT NULL DEFAULT 'success',
    entry_id TEXT,
    store_id TEXT,
    internet_message_id TEXT,
    error_message TEXT,
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_emails_received_time ON emails(received_time);
CREATE INDEX IF NOT EXISTS idx_emails_processing_status ON emails(processing_status);
CREATE INDEX IF NOT EXISTS idx_emails_internet_message_id ON emails(internet_message_id);
CREATE INDEX IF NOT EXISTS idx_emails_conversation_id ON emails(conversation_id);
-- idx_emails_deleted_at is created in DatabaseConnection._ensure_emails_deleted_at
-- after the column is added on existing databases.
