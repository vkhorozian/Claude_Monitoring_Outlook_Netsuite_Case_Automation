"""SQLite database connection management."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


class DatabaseConnection:
    """Manages SQLite connection lifecycle and schema initialization."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._connection: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        """Open a database connection and ensure schema exists."""
        if self._connection is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._connection = sqlite3.connect(
                str(self.db_path),
                check_same_thread=False,
                timeout=30,
            )
            self._connection.row_factory = sqlite3.Row
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._initialize_schema()
            self._run_migrations()
        return self._connection

    def close(self) -> None:
        """Close the database connection."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def _initialize_schema(self) -> None:
        assert self._connection is not None
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        self._connection.executescript(schema_sql)
        # Existing DBs keep the old CREATE TABLE shape; add soft-delete before any
        # queries or indexes that reference deleted_at.
        self._ensure_emails_deleted_at()
        self._connection.commit()

    def _run_migrations(self) -> None:
        assert self._connection is not None
        if not MIGRATIONS_DIR.exists():
            return
        for migration_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
            migration_sql = migration_file.read_text(encoding="utf-8")
            self._connection.executescript(migration_sql)
        self._ensure_ai_analysis_columns()
        self._ensure_conversation_index()
        self._ensure_emails_deleted_at()
        self._ensure_phase4_tables()
        self._connection.commit()

    def _ensure_conversation_index(self) -> None:
        """Idempotent index for conversation timeline lookups on existing DBs."""
        assert self._connection is not None
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_emails_conversation_id ON emails(conversation_id)"
        )

    def _ensure_emails_deleted_at(self) -> None:
        """Soft-delete column for undoable removes."""
        assert self._connection is not None
        existing = {
            row[1]
            for row in self._connection.execute("PRAGMA table_info(emails)").fetchall()
        }
        if not existing:
            return
        if "deleted_at" not in existing:
            self._connection.execute("ALTER TABLE emails ADD COLUMN deleted_at TEXT")
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_emails_deleted_at ON emails(deleted_at)"
        )

    def _ensure_ai_analysis_columns(self) -> None:
        """Add new AI analysis columns idempotently on existing databases."""
        assert self._connection is not None
        existing = {
            row[1]
            for row in self._connection.execute("PRAGMA table_info(ai_analysis)").fetchall()
        }
        if not existing:
            return
        extra_columns = {
            "tasks_already_performed": "TEXT",
            "missing_fields": "TEXT",
            "ambiguities": "TEXT",
            "routing_notes": "TEXT",
            "suggested_priority_reason": "TEXT",
            "project_name_hint": "TEXT",
            "customer_name_hint": "TEXT",
            "contact_name_hint": "TEXT",
            "ns_project_id": "TEXT",
            "ns_customer_id": "TEXT",
            "ns_contact_id": "TEXT",
            "ns_priority_id": "TEXT",
            "ns_case_type_id": "TEXT",
            "ns_category_id": "TEXT",
            "ns_timezone_id": "TEXT",
            "ready_for_netsuite": "INTEGER NOT NULL DEFAULT 0",
        }
        for name, col_type in extra_columns.items():
            if name not in existing:
                self._connection.execute(
                    f"ALTER TABLE ai_analysis ADD COLUMN {name} {col_type}"
                )

    def _ensure_phase4_tables(self) -> None:
        """Ensure spend-state seed row exists after phase-4 migrations."""
        assert self._connection is not None
        self._connection.execute(
            """
            INSERT OR IGNORE INTO ai_spend_state (id, period_start, updated_at)
            VALUES (1, datetime('now'), datetime('now'))
            """
        )

    def __enter__(self) -> sqlite3.Connection:
        return self.connect()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
