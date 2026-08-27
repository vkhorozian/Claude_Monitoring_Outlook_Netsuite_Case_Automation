"""Repositories for AI usage, spend state, NetSuite ops, and case linkage."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.database.connection import DatabaseConnection

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class OpsRepository:
    """Persistence for phase-4 operational tables."""

    def __init__(self, db: DatabaseConnection) -> None:
        self._db = db

    @property
    def connection(self):
        return self._db.connect()

    # --- AI usage events ---

    def insert_usage_event(self, data: dict[str, Any]) -> int:
        cols = [
            "created_at",
            "email_id",
            "analysis_id",
            "model",
            "prompt_version",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "estimated_cost_usd",
            "status",
            "retry_count",
            "error_message",
            "duration_ms",
            "counted_toward_spend",
        ]
        payload = {k: data.get(k) for k in cols}
        if not payload.get("created_at"):
            payload["created_at"] = _utc_now_iso()
        placeholders = ", ".join("?" for _ in cols)
        cursor = self.connection.execute(
            f"INSERT INTO ai_usage_events ({', '.join(cols)}) VALUES ({placeholders})",
            tuple(payload[c] for c in cols),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def usage_metrics(
        self,
        *,
        since: str | None = None,
    ) -> dict[str, Any]:
        where = ""
        params: list[Any] = []
        if since:
            where = "WHERE created_at >= ?"
            params.append(since)

        row = self.connection.execute(
            f"""
            SELECT
                COUNT(*) AS total_requests,
                SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS successful,
                SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS failed,
                SUM(CASE WHEN retry_count > 0 THEN 1 ELSE 0 END) AS retries,
                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,
                COALESCE(SUM(total_tokens), 0) AS total_tokens,
                COALESCE(SUM(CASE WHEN counted_toward_spend = 1
                    THEN estimated_cost_usd ELSE 0 END), 0) AS estimated_cost,
                COALESCE(AVG(duration_ms), 0) AS avg_duration_ms
            FROM ai_usage_events
            {where}
            """,
            params,
        ).fetchone()

        by_model = self.connection.execute(
            f"""
            SELECT model,
                   COUNT(*) AS requests,
                   COALESCE(SUM(total_tokens), 0) AS tokens,
                   COALESCE(SUM(CASE WHEN counted_toward_spend = 1
                       THEN estimated_cost_usd ELSE 0 END), 0) AS cost
            FROM ai_usage_events
            {where}
            GROUP BY model
            ORDER BY cost DESC
            """,
            params,
        ).fetchall()

        series = self.connection.execute(
            f"""
            SELECT substr(created_at, 1, 10) AS day,
                   COUNT(*) AS requests,
                   COALESCE(SUM(total_tokens), 0) AS tokens,
                   COALESCE(SUM(CASE WHEN counted_toward_spend = 1
                       THEN estimated_cost_usd ELSE 0 END), 0) AS cost
            FROM ai_usage_events
            {where}
            GROUP BY day
            ORDER BY day ASC
            """,
            params,
        ).fetchall()

        total = int(row["total_requests"] or 0)
        cost = float(row["estimated_cost"] or 0)
        tokens = int(row["total_tokens"] or 0)
        return {
            "total_requests": total,
            "successful": int(row["successful"] or 0),
            "failed": int(row["failed"] or 0),
            "retries": int(row["retries"] or 0),
            "input_tokens": int(row["input_tokens"] or 0),
            "output_tokens": int(row["output_tokens"] or 0),
            "total_tokens": tokens,
            "estimated_cost_usd": cost,
            "avg_duration_ms": float(row["avg_duration_ms"] or 0),
            "avg_cost_per_request": (cost / total) if total else 0.0,
            "avg_tokens_per_request": (tokens / total) if total else 0.0,
            "error_rate": ((int(row["failed"] or 0) / total) if total else 0.0),
            "by_model": [dict(r) for r in by_model],
            "series": [dict(r) for r in series],
            "estimated_note": "Estimated usage — not finalized billing",
        }

    def clear_usage_events(self) -> int:
        cursor = self.connection.execute("DELETE FROM ai_usage_events")
        self.connection.commit()
        return cursor.rowcount

    # --- Spend state ---

    def get_spend_state(self) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT * FROM ai_spend_state WHERE id = 1"
        ).fetchone()
        if not row:
            now = _utc_now_iso()
            self.connection.execute(
                """
                INSERT INTO ai_spend_state (id, period_start, updated_at)
                VALUES (1, ?, ?)
                """,
                (now, now),
            )
            self.connection.commit()
            row = self.connection.execute(
                "SELECT * FROM ai_spend_state WHERE id = 1"
            ).fetchone()
        return dict(row)

    def update_spend_state(self, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = _utc_now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in fields)
        self.connection.execute(
            f"UPDATE ai_spend_state SET {set_clause} WHERE id = 1",
            list(fields.values()),
        )
        self.connection.commit()

    def add_spend(self, tokens: int, cost_usd: float) -> dict[str, Any]:
        state = self.get_spend_state()
        new_tokens = int(state.get("cumulative_tokens") or 0) + max(0, tokens)
        new_cost = float(state.get("cumulative_cost_usd") or 0) + max(0.0, cost_usd)
        self.update_spend_state(
            cumulative_tokens=new_tokens,
            cumulative_cost_usd=new_cost,
        )
        return self.get_spend_state()

    def reset_spend_period(self) -> dict[str, Any]:
        now = _utc_now_iso()
        self.update_spend_state(
            period_start=now,
            cumulative_tokens=0,
            cumulative_cost_usd=0,
            alert_sent_at=None,
            alert_period_key=None,
        )
        return self.get_spend_state()

    # --- NetSuite ops log ---

    def insert_ns_op(self, data: dict[str, Any]) -> int:
        cols = [
            "created_at",
            "operation",
            "source",
            "email_id",
            "success",
            "http_status",
            "duration_ms",
            "request_summary",
            "response_summary",
            "error_message",
        ]
        payload = {k: data.get(k) for k in cols}
        if not payload.get("created_at"):
            payload["created_at"] = _utc_now_iso()
        if isinstance(payload.get("request_summary"), (dict, list)):
            payload["request_summary"] = json.dumps(payload["request_summary"])
        if isinstance(payload.get("response_summary"), (dict, list)):
            payload["response_summary"] = json.dumps(payload["response_summary"])
        placeholders = ", ".join("?" for _ in cols)
        cursor = self.connection.execute(
            f"INSERT INTO netsuite_ops_log ({', '.join(cols)}) VALUES ({placeholders})",
            tuple(payload[c] for c in cols),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def list_ns_ops(self, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT * FROM netsuite_ops_log
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def clear_ns_ops(self) -> int:
        cursor = self.connection.execute("DELETE FROM netsuite_ops_log")
        self.connection.commit()
        return cursor.rowcount

    # --- email_netsuite_cases ---

    def get_case_link(self, email_id: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            """
            SELECT * FROM email_netsuite_cases
            WHERE email_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (email_id,),
        ).fetchone()
        return dict(row) if row else None

    def get_case_by_idempotency(self, key: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM email_netsuite_cases WHERE idempotency_key = ?",
            (key,),
        ).fetchone()
        return dict(row) if row else None

    def upsert_case_link(self, data: dict[str, Any]) -> int:
        existing = self.get_case_by_idempotency(data["idempotency_key"])
        now = _utc_now_iso()
        if existing:
            fields = {k: v for k, v in data.items() if k != "idempotency_key"}
            fields["updated_at"] = now
            if isinstance(fields.get("request_payload_redacted"), (dict, list)):
                fields["request_payload_redacted"] = json.dumps(fields["request_payload_redacted"])
            set_clause = ", ".join(f"{k} = ?" for k in fields)
            self.connection.execute(
                f"UPDATE email_netsuite_cases SET {set_clause} WHERE idempotency_key = ?",
                [*fields.values(), data["idempotency_key"]],
            )
            self.connection.commit()
            return int(existing["id"])
        cols = {
            "email_id": data["email_id"],
            "conversation_id": data.get("conversation_id"),
            "entry_id": data.get("entry_id"),
            "internet_message_id": data.get("internet_message_id"),
            "netsuite_internal_id": data.get("netsuite_internal_id"),
            "netsuite_case_number": data.get("netsuite_case_number"),
            "status": data.get("status", "pending"),
            "idempotency_key": data["idempotency_key"],
            "last_error": data.get("last_error"),
            "request_payload_redacted": data.get("request_payload_redacted"),
            "reply_status": data.get("reply_status", "not_started"),
            "reply_idempotency_key": data.get("reply_idempotency_key"),
            "reply_sent_at": data.get("reply_sent_at"),
            "reply_error": data.get("reply_error"),
            "created_at": now,
            "updated_at": now,
        }
        if isinstance(cols.get("request_payload_redacted"), (dict, list)):
            cols["request_payload_redacted"] = json.dumps(cols["request_payload_redacted"])
        placeholders = ", ".join("?" for _ in cols)
        cursor = self.connection.execute(
            f"INSERT INTO email_netsuite_cases ({', '.join(cols)}) VALUES ({placeholders})",
            tuple(cols.values()),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def update_case_link(self, link_id: int, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = _utc_now_iso()
        if isinstance(fields.get("request_payload_redacted"), (dict, list)):
            fields["request_payload_redacted"] = json.dumps(fields["request_payload_redacted"])
        set_clause = ", ".join(f"{k} = ?" for k in fields)
        self.connection.execute(
            f"UPDATE email_netsuite_cases SET {set_clause} WHERE id = ?",
            [*fields.values(), link_id],
        )
        self.connection.commit()

    def clear_case_links(self) -> int:
        cursor = self.connection.execute("DELETE FROM email_netsuite_cases")
        self.connection.commit()
        return cursor.rowcount

    def clear_all_phase4(self) -> dict[str, int]:
        return {
            "usage_events_deleted": self.clear_usage_events(),
            "ns_ops_deleted": self.clear_ns_ops(),
            "case_links_deleted": self.clear_case_links(),
        }
