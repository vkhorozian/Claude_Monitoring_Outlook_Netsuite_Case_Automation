"""Email and AI analysis data access layer."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from app.database.connection import DatabaseConnection
from app.database.query_builder import (
    FROM_EMAILS_WITH_AI,
    SELECT_EMAILS_WITH_AI,
    EmailQueryBuilder,
    EmailQueryParams,
)
from app.email.models import NormalizedEmail, utc_now_iso

logger = logging.getLogger(__name__)


@dataclass
class EmailSearchRow:
    """One emails-list row: ingestion record plus latest AI analysis meta."""

    email: NormalizedEmail
    ai_confidence: float | None = None
    ai_status: str | None = None
    ai_needs_human_review: bool = False


class EmailRepository:
    """Repository for email persistence operations."""

    def __init__(self, db: DatabaseConnection) -> None:
        self._db = db

    @property
    def connection(self) -> sqlite3.Connection:
        return self._db.connect()

    def exists(self, email_id: str) -> bool:
        """Check whether an email with the given ID already exists."""
        cursor = self.connection.execute(
            "SELECT 1 FROM emails WHERE email_id = ? LIMIT 1",
            (email_id,),
        )
        return cursor.fetchone() is not None

    def insert(self, email: NormalizedEmail) -> bool:
        """
        Insert an email record.

        Returns True if inserted, False if duplicate.
        """
        if self.exists(email.email_id):
            logger.debug("Duplicate email skipped: %s", email.email_id)
            return False

        data = email.to_dict()
        columns = ", ".join(data.keys())
        placeholders = ", ".join("?" for _ in data)
        values = tuple(
            int(v) if k in ("has_attachments", "is_read") and isinstance(v, bool) else v
            for k, v in data.items()
        )

        try:
            self.connection.execute(
                f"INSERT INTO emails ({columns}) VALUES ({placeholders})",
                values,
            )
            self.connection.commit()
            logger.debug("Inserted email: %s", email.email_id)
            return True
        except sqlite3.IntegrityError:
            self.connection.rollback()
            logger.debug("Duplicate email skipped (integrity): %s", email.email_id)
            return False

    def get_by_id(self, email_id: str) -> NormalizedEmail | None:
        """Retrieve a single active (not soft-deleted) email by ID."""
        cursor = self.connection.execute(
            "SELECT * FROM emails WHERE email_id = ? AND deleted_at IS NULL",
            (email_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return NormalizedEmail.from_row(dict(row))

    def list_by_conversation_id(
        self,
        conversation_id: str,
        *,
        exclude_email_id: str | None = None,
    ) -> list[NormalizedEmail]:
        """Return emails in a conversation ordered oldest → newest."""
        if not conversation_id or not conversation_id.strip():
            return []

        query = (
            "SELECT * FROM emails WHERE conversation_id = ? AND deleted_at IS NULL"
        )
        params: list[Any] = [conversation_id.strip()]
        if exclude_email_id:
            query += " AND email_id != ?"
            params.append(exclude_email_id)
        query += " ORDER BY received_time ASC, email_id ASC"

        cursor = self.connection.execute(query, params)
        return [NormalizedEmail.from_row(dict(row)) for row in cursor.fetchall()]

    def get_many(
        self,
        filters: dict[str, Any] | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[NormalizedEmail]:
        """Retrieve multiple emails with optional filters."""
        query = "SELECT * FROM emails"
        params: list[Any] = []
        clauses = ["deleted_at IS NULL"]
        if filters:
            for key, value in filters.items():
                clauses.append(f"{key} = ?")
                params.append(value)
        query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY received_time DESC"
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])

        cursor = self.connection.execute(query, params)
        return [NormalizedEmail.from_row(dict(row)) for row in cursor.fetchall()]

    def count(self, filters: dict[str, Any] | None = None) -> int:
        """Count emails matching optional filters."""
        query = "SELECT COUNT(*) FROM emails"
        params: list[Any] = []
        clauses = ["deleted_at IS NULL"]
        if filters:
            for key, value in filters.items():
                clauses.append(f"{key} = ?")
                params.append(value)
        query += " WHERE " + " AND ".join(clauses)

        cursor = self.connection.execute(query, params)
        result = cursor.fetchone()
        return int(result[0]) if result else 0

    def update_status(
        self,
        email_id: str,
        status: str,
        error_message: str | None = None,
    ) -> bool:
        """Update processing status for an email."""
        cursor = self.connection.execute(
            """
            UPDATE emails
            SET processing_status = ?, error_message = ?, processed_at = ?
            WHERE email_id = ?
            """,
            (status, error_message, utc_now_iso(), email_id),
        )
        self.connection.commit()
        return cursor.rowcount > 0

    def increment_new_email_count(self) -> None:
        """Increment the live-update signal counter."""
        self.connection.execute(
            """
            INSERT INTO events (id, new_email_count, updated_at)
            VALUES (1, 1, ?)
            ON CONFLICT(id) DO UPDATE
                SET new_email_count = new_email_count + 1,
                    updated_at = excluded.updated_at
            """,
            (utc_now_iso(),),
        )
        self.connection.commit()

    def get_new_email_count(self) -> int:
        """Return the current live-update signal counter."""
        cursor = self.connection.execute(
            "SELECT new_email_count FROM events WHERE id = 1"
        )
        row = cursor.fetchone()
        return int(row[0]) if row else 0

    def clear_all_testing_data(self) -> dict[str, int]:
        """Delete all emails, AI analyses, ops data; reset live-update counter."""
        conn = self.connection
        from app.database.ops_repository import OpsRepository

        ops = OpsRepository(self._db)
        phase4 = ops.clear_all_phase4()
        # Reset spend state row
        now = utc_now_iso()
        ops.update_spend_state(
            period_start=now,
            cumulative_tokens=0,
            cumulative_cost_usd=0,
            alert_sent_at=None,
            alert_period_key=None,
            ai_paused=0,
            pause_reason=None,
            paused_at=None,
            paused_by=None,
        )
        analyses_cursor = conn.execute("DELETE FROM ai_analysis")
        emails_cursor = conn.execute("DELETE FROM emails")
        conn.execute(
            """
            UPDATE events
            SET new_email_count = 0, updated_at = ?
            WHERE id = 1
            """,
            (utc_now_iso(),),
        )
        conn.commit()
        return {
            "emails_deleted": emails_cursor.rowcount,
            "analyses_deleted": analyses_cursor.rowcount,
            **phase4,
        }

    def delete_by_ids(self, email_ids: list[str]) -> dict[str, int]:
        """Soft-delete specific emails (analyses kept for undo restore)."""
        if not email_ids:
            return {"emails_deleted": 0, "analyses_deleted": 0, "email_ids": []}

        unique_ids = list(dict.fromkeys(email_ids))
        placeholders = ", ".join("?" for _ in unique_ids)
        now = utc_now_iso()
        conn = self.connection
        cursor = conn.execute(
            f"""
            UPDATE emails
            SET deleted_at = ?
            WHERE email_id IN ({placeholders}) AND deleted_at IS NULL
            """,
            [now, *unique_ids],
        )
        conn.commit()
        deleted_ids = [
            email_id
            for email_id in unique_ids
            if self._is_soft_deleted(email_id)
        ]
        # Cancel in-flight AI so soft-deleted mail does not keep burning tokens
        if deleted_ids:
            try:
                AIAnalysisRepository(self._db).cancel_all_active_for_emails(deleted_ids)
            except Exception as exc:
                logger.warning("Failed to cancel AI for soft-deleted emails: %s", exc)
        return {
            "emails_deleted": cursor.rowcount,
            "analyses_deleted": 0,
            "email_ids": deleted_ids,
        }

    def _is_soft_deleted(self, email_id: str) -> bool:
        cursor = self.connection.execute(
            "SELECT 1 FROM emails WHERE email_id = ? AND deleted_at IS NOT NULL LIMIT 1",
            (email_id,),
        )
        return cursor.fetchone() is not None

    def restore_by_ids(self, email_ids: list[str]) -> dict[str, int]:
        """Undo soft-delete for the given emails."""
        if not email_ids:
            return {"emails_restored": 0, "email_ids": []}

        unique_ids = list(dict.fromkeys(email_ids))
        placeholders = ", ".join("?" for _ in unique_ids)
        cursor = self.connection.execute(
            f"""
            UPDATE emails
            SET deleted_at = NULL
            WHERE email_id IN ({placeholders}) AND deleted_at IS NOT NULL
            """,
            unique_ids,
        )
        self.connection.commit()
        restored_ids = [
            email_id
            for email_id in unique_ids
            if self.get_by_id(email_id) is not None
        ]
        return {
            "emails_restored": cursor.rowcount,
            "email_ids": restored_ids,
        }

    def purge_deleted_by_ids(self, email_ids: list[str]) -> dict[str, int]:
        """Permanently remove soft-deleted emails and their analyses."""
        if not email_ids:
            return {"emails_deleted": 0, "analyses_deleted": 0}

        unique_ids = list(dict.fromkeys(email_ids))
        placeholders = ", ".join("?" for _ in unique_ids)
        conn = self.connection
        # Only purge rows that are still soft-deleted
        soft = conn.execute(
            f"""
            SELECT email_id FROM emails
            WHERE email_id IN ({placeholders}) AND deleted_at IS NOT NULL
            """,
            unique_ids,
        ).fetchall()
        purge_ids = [row["email_id"] for row in soft]
        if not purge_ids:
            return {"emails_deleted": 0, "analyses_deleted": 0}

        purge_placeholders = ", ".join("?" for _ in purge_ids)
        analyses_cursor = conn.execute(
            f"DELETE FROM ai_analysis WHERE email_id IN ({purge_placeholders})",
            purge_ids,
        )
        emails_cursor = conn.execute(
            f"DELETE FROM emails WHERE email_id IN ({purge_placeholders})",
            purge_ids,
        )
        conn.commit()
        return {
            "emails_deleted": emails_cursor.rowcount,
            "analyses_deleted": analyses_cursor.rowcount,
        }


    def search(self, params: EmailQueryParams) -> list[EmailSearchRow]:
        """Search and filter emails with pagination and latest AI meta."""
        where_clause, values = EmailQueryBuilder.build_where(params)
        order_by = EmailQueryBuilder.build_order_by(params)
        limit_clause, limit_values = EmailQueryBuilder.build_limit(params)

        query = (
            f"{SELECT_EMAILS_WITH_AI} {FROM_EMAILS_WITH_AI}"
            f"{where_clause}{order_by}{limit_clause}"
        )
        cursor = self.connection.execute(query, values + limit_values)
        rows: list[EmailSearchRow] = []
        for raw in cursor.fetchall():
            data = dict(raw)
            confidence = data.get("ai_confidence")
            rows.append(
                EmailSearchRow(
                    email=NormalizedEmail.from_row(data),
                    ai_confidence=float(confidence) if confidence is not None else None,
                    ai_status=data.get("ai_status"),
                    ai_needs_human_review=bool(int(data.get("ai_needs_human_review") or 0)),
                )
            )
        return rows

    def search_count(self, params: EmailQueryParams) -> int:
        """Count emails matching search/filter parameters."""
        where_clause, values = EmailQueryBuilder.build_where(params)
        query = f"SELECT COUNT(*) {FROM_EMAILS_WITH_AI}{where_clause}"
        cursor = self.connection.execute(query, values)
        result = cursor.fetchone()
        return int(result[0]) if result else 0

    def get_stats(self, folder: str | None = None) -> dict[str, int]:
        """Return aggregated email statistics for the dashboard."""
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        week_start = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        ).isoformat()

        where_clause = " WHERE deleted_at IS NULL"
        if folder:
            where_clause = " WHERE deleted_at IS NULL AND folder = ?"
            params: tuple[object, ...] = (today_start, week_start, folder)
        else:
            params = (today_start, week_start)

        cursor = self.connection.execute(
            f"""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN is_read = 0 THEN 1 ELSE 0 END) AS unread,
                SUM(CASE WHEN received_time >= ? THEN 1 ELSE 0 END) AS today,
                SUM(CASE WHEN received_time >= ? THEN 1 ELSE 0 END) AS this_week,
                SUM(CASE WHEN has_attachments = 1 THEN 1 ELSE 0 END) AS with_attachments,
                SUM(CASE WHEN processing_status = 'failed' THEN 1 ELSE 0 END) AS failures
            FROM emails{where_clause}
            """,
            params,
        )
        row = cursor.fetchone()
        if row is None:
            return {
                "total": 0,
                "unread": 0,
                "today": 0,
                "this_week": 0,
                "with_attachments": 0,
                "failures": 0,
            }
        return {
            "total": int(row["total"] or 0),
            "unread": int(row["unread"] or 0),
            "today": int(row["today"] or 0),
            "this_week": int(row["this_week"] or 0),
            "with_attachments": int(row["with_attachments"] or 0),
            "failures": int(row["failures"] or 0),
        }

    def get_distinct_values(self, column: str) -> list[str]:
        """Return distinct non-null values for a whitelisted column."""
        safe_column = EmailQueryBuilder.validate_distinct_column(column)
        cursor = self.connection.execute(
            f"""
            SELECT DISTINCT {safe_column} AS value
            FROM emails
            WHERE {safe_column} IS NOT NULL AND {safe_column} != '' AND deleted_at IS NULL
            ORDER BY {safe_column} ASC
            """
        )
        return [str(row["value"]) for row in cursor.fetchall()]

    def update_read_status(self, email_id: str, is_read: bool) -> bool:
        """Update read/unread status in the database only."""
        cursor = self.connection.execute(
            """
            UPDATE emails
            SET is_read = ?, processed_at = ?
            WHERE email_id = ?
            """,
            (1 if is_read else 0, utc_now_iso(), email_id),
        )
        self.connection.commit()
        return cursor.rowcount > 0


class AIAnalysisRepository:
    """Data access layer for AI analysis records."""

    def __init__(self, db: DatabaseConnection) -> None:
        self._db = db

    @property
    def connection(self) -> sqlite3.Connection:
        return self._db.connect()

    def create(self, email_id: str) -> int:
        """Create a new pending analysis record. Returns the new row id."""
        from app.ai.models import AI_STATUS_PENDING

        now = utc_now_iso()
        cursor = self.connection.execute(
            """
            INSERT INTO ai_analysis
                (email_id, processing_status, retry_count, created_at, updated_at)
            VALUES (?, ?, 0, ?, ?)
            """,
            (email_id, AI_STATUS_PENDING, now, now),
        )
        self.connection.commit()
        return cursor.lastrowid  # type: ignore[return-value]

    def get_latest_for_email(self, email_id: str):
        """Return the most recent analysis for an email, or None."""
        from app.ai.models import AIAnalysis

        cursor = self.connection.execute(
            "SELECT * FROM ai_analysis WHERE email_id = ? ORDER BY created_at DESC LIMIT 1",
            (email_id,),
        )
        row = cursor.fetchone()
        return AIAnalysis.from_row(dict(row)) if row else None

    def get_by_id(self, analysis_id: int):
        """Return analysis by primary key, or None."""
        from app.ai.models import AIAnalysis

        cursor = self.connection.execute(
            "SELECT * FROM ai_analysis WHERE id = ?",
            (analysis_id,),
        )
        row = cursor.fetchone()
        return AIAnalysis.from_row(dict(row)) if row else None

    def get_pending(self, limit: int = 10) -> list:
        """Return pending analyses ordered by creation time."""
        from app.ai.models import AIAnalysis, AI_STATUS_PENDING

        cursor = self.connection.execute(
            "SELECT * FROM ai_analysis WHERE processing_status = ? ORDER BY created_at ASC LIMIT ?",
            (AI_STATUS_PENDING, limit),
        )
        return [AIAnalysis.from_row(dict(r)) for r in cursor.fetchall()]

    def set_processing(self, analysis_id: int) -> bool:
        """Mark an analysis as currently processing. Returns False if not pending."""
        from app.ai.models import AI_STATUS_PENDING, AI_STATUS_PROCESSING

        cursor = self.connection.execute(
            """
            UPDATE ai_analysis
            SET processing_status = ?, updated_at = ?
            WHERE id = ? AND processing_status = ?
            """,
            (AI_STATUS_PROCESSING, utc_now_iso(), analysis_id, AI_STATUS_PENDING),
        )
        self.connection.commit()
        return cursor.rowcount > 0

    def save_result(self, analysis_id: int, data: dict[str, Any]) -> None:
        """Persist validated AI results."""
        data["updated_at"] = utc_now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in data)
        values = list(data.values()) + [analysis_id]
        self.connection.execute(
            f"UPDATE ai_analysis SET {set_clause} WHERE id = ?",
            values,
        )
        self.connection.commit()

    def cancel(self, analysis_id: int) -> bool:
        """Cancel a pending or in-flight analysis. Returns True if a row was updated."""
        from app.ai.models import (
            AI_STATUS_CANCELLED,
            AI_STATUS_PENDING,
            AI_STATUS_PROCESSING,
        )

        cursor = self.connection.execute(
            """
            UPDATE ai_analysis
            SET processing_status = ?, error_message = ?, updated_at = ?
            WHERE id = ? AND processing_status IN (?, ?)
            """,
            (
                AI_STATUS_CANCELLED,
                "Cancelled by user",
                utc_now_iso(),
                analysis_id,
                AI_STATUS_PENDING,
                AI_STATUS_PROCESSING,
            ),
        )
        self.connection.commit()
        return cursor.rowcount > 0

    def cancel_latest_for_email(self, email_id: str) -> bool:
        """Cancel the latest pending/processing analysis for an email."""
        from app.ai.models import AI_STATUS_PENDING, AI_STATUS_PROCESSING

        analysis = self.get_latest_for_email(email_id)
        if analysis is None or analysis.id is None:
            return False
        if analysis.processing_status not in (
            AI_STATUS_PENDING,
            AI_STATUS_PROCESSING,
        ):
            return False
        return self.cancel(analysis.id)

    def reclaim_stuck_processing(self, timeout_seconds: int) -> int:
        """Reset processing rows older than timeout back to pending. Returns count."""
        from app.ai.models import AI_STATUS_PENDING, AI_STATUS_PROCESSING

        if timeout_seconds <= 0:
            return 0
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=int(timeout_seconds))
        rows = self.connection.execute(
            "SELECT id, updated_at FROM ai_analysis WHERE processing_status = ?",
            (AI_STATUS_PROCESSING,),
        ).fetchall()
        reclaimed = 0
        now = utc_now_iso()
        for row in rows:
            raw = row["updated_at"] or ""
            try:
                ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if ts > cutoff:
                continue
            self.connection.execute(
                """
                UPDATE ai_analysis
                SET processing_status = ?,
                    error_message = COALESCE(error_message, '') || ' [reclaimed from stuck processing]',
                    retry_count = retry_count + 1,
                    updated_at = ?
                WHERE id = ? AND processing_status = ?
                """,
                (AI_STATUS_PENDING, now, row["id"], AI_STATUS_PROCESSING),
            )
            reclaimed += 1
        if reclaimed:
            self.connection.commit()
        return reclaimed

    def cancel_all_active_for_emails(self, email_ids: list[str]) -> int:
        """Cancel pending/processing analyses for soft-deleted emails."""
        from app.ai.models import (
            AI_STATUS_CANCELLED,
            AI_STATUS_PENDING,
            AI_STATUS_PROCESSING,
        )

        if not email_ids:
            return 0
        unique_ids = list(dict.fromkeys(email_ids))
        placeholders = ", ".join("?" for _ in unique_ids)
        cursor = self.connection.execute(
            f"""
            UPDATE ai_analysis
            SET processing_status = ?, error_message = ?, updated_at = ?
            WHERE email_id IN ({placeholders})
              AND processing_status IN (?, ?)
            """,
            [
                AI_STATUS_CANCELLED,
                "Cancelled: email soft-deleted",
                utc_now_iso(),
                *unique_ids,
                AI_STATUS_PENDING,
                AI_STATUS_PROCESSING,
            ],
        )
        self.connection.commit()
        return cursor.rowcount

    def mark_failed(
        self, analysis_id: int, error_message: str, retry_count: int, final: bool = False
    ) -> None:
        """Record a failure; set status to failed if final, else back to pending."""
        from app.ai.models import AI_STATUS_FAILED, AI_STATUS_PENDING

        status = AI_STATUS_FAILED if final else AI_STATUS_PENDING
        self.connection.execute(
            """
            UPDATE ai_analysis
            SET processing_status = ?, error_message = ?, retry_count = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, error_message, retry_count, utc_now_iso(), analysis_id),
        )
        self.connection.commit()

    def count_by_status(self, folder: str | None = None) -> dict[str, int]:
        """Return counts grouped by processing_status."""
        if folder:
            cursor = self.connection.execute(
                """
                SELECT a.processing_status, COUNT(*) AS cnt
                FROM ai_analysis a
                JOIN emails e ON e.email_id = a.email_id
                WHERE e.folder = ? AND e.deleted_at IS NULL
                GROUP BY a.processing_status
                """,
                (folder,),
            )
        else:
            cursor = self.connection.execute(
                """
                SELECT a.processing_status, COUNT(*) AS cnt
                FROM ai_analysis a
                JOIN emails e ON e.email_id = a.email_id
                WHERE e.deleted_at IS NULL
                GROUP BY a.processing_status
                """
            )
        return {row["processing_status"]: int(row["cnt"]) for row in cursor.fetchall()}

    def get_ai_stats(self, folder: str | None = None) -> dict[str, int]:
        """Aggregate AI dashboard statistics."""
        from app.ai.models import (
            AI_STATUS_COMPLETED,
            AI_STATUS_FAILED,
            AI_STATUS_PENDING,
            AI_STATUS_PROCESSING,
            AI_STATUS_REVIEW_REQUIRED,
        )

        status_counts = self.count_by_status(folder=folder)

        if folder:
            cursor = self.connection.execute(
                """
                SELECT
                    SUM(CASE WHEN a.priority = 'high' THEN 1 ELSE 0 END) AS high_priority,
                    SUM(CASE WHEN a.priority = 'urgent' THEN 1 ELSE 0 END) AS urgent_priority,
                    SUM(CASE WHEN a.technician_required = 1 THEN 1 ELSE 0 END) AS technician_required,
                    SUM(CASE WHEN a.needs_human_review = 1 THEN 1 ELSE 0 END) AS needs_review
                FROM ai_analysis a
                JOIN emails e ON e.email_id = a.email_id
                WHERE a.processing_status = ? AND e.folder = ? AND e.deleted_at IS NULL
                """,
                (AI_STATUS_COMPLETED, folder),
            )
        else:
            cursor = self.connection.execute(
                """
                SELECT
                    SUM(CASE WHEN a.priority = 'high' THEN 1 ELSE 0 END) AS high_priority,
                    SUM(CASE WHEN a.priority = 'urgent' THEN 1 ELSE 0 END) AS urgent_priority,
                    SUM(CASE WHEN a.technician_required = 1 THEN 1 ELSE 0 END) AS technician_required,
                    SUM(CASE WHEN a.needs_human_review = 1 THEN 1 ELSE 0 END) AS needs_review
                FROM ai_analysis a
                JOIN emails e ON e.email_id = a.email_id
                WHERE a.processing_status = ? AND e.deleted_at IS NULL
                """,
                (AI_STATUS_COMPLETED,),
            )
        row = cursor.fetchone() or {}

        emails_with_no_analysis = self._count_emails_without_analysis(folder=folder)

        return {
            "analyzed": status_counts.get(AI_STATUS_COMPLETED, 0),
            "pending": status_counts.get(AI_STATUS_PENDING, 0)
                       + status_counts.get(AI_STATUS_PROCESSING, 0),
            "failed": status_counts.get(AI_STATUS_FAILED, 0),
            "review_required": status_counts.get(AI_STATUS_REVIEW_REQUIRED, 0)
                               + int(row["needs_review"] or 0 if row else 0),
            "high_priority": int(row["high_priority"] or 0 if row else 0),
            "urgent": int(row["urgent_priority"] or 0 if row else 0),
            "technician_required": int(row["technician_required"] or 0 if row else 0),
            "awaiting_analysis": emails_with_no_analysis,
        }

    def _count_emails_without_analysis(self, folder: str | None = None) -> int:
        if folder:
            cursor = self.connection.execute(
                """
                SELECT COUNT(*) FROM emails
                WHERE folder = ?
                  AND deleted_at IS NULL
                  AND email_id NOT IN (SELECT DISTINCT email_id FROM ai_analysis)
                """,
                (folder,),
            )
        else:
            cursor = self.connection.execute(
                """
                SELECT COUNT(*) FROM emails
                WHERE deleted_at IS NULL
                  AND email_id NOT IN (SELECT DISTINCT email_id FROM ai_analysis)
                """
            )
        row = cursor.fetchone()
        return int(row[0]) if row else 0

    def get_queue(self, limit: int = 50) -> list:
        """Return the AI processing queue (pending + processing)."""
        from app.ai.models import AIAnalysis, AI_STATUS_PENDING, AI_STATUS_PROCESSING

        cursor = self.connection.execute(
            """
            SELECT * FROM ai_analysis
            WHERE processing_status IN (?, ?)
            ORDER BY created_at ASC
            LIMIT ?
            """,
            (AI_STATUS_PENDING, AI_STATUS_PROCESSING, limit),
        )
        return [AIAnalysis.from_row(dict(r)) for r in cursor.fetchall()]

    def email_has_pending_or_processing(self, email_id: str) -> bool:
        """Return True if the email already has a pending/processing analysis."""
        from app.ai.models import AI_STATUS_PENDING, AI_STATUS_PROCESSING

        cursor = self.connection.execute(
            """
            SELECT 1 FROM ai_analysis
            WHERE email_id = ? AND processing_status IN (?, ?)
            LIMIT 1
            """,
            (email_id, AI_STATUS_PENDING, AI_STATUS_PROCESSING),
        )
        return cursor.fetchone() is not None

