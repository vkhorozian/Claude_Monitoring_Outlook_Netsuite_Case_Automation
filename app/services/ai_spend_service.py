"""AI spend tracking, alerts, and hard-pause guardrails."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from app.ai.pricing import estimate_cost_usd, format_cost_usd
from app.config.settings import Settings
from app.database.ops_repository import OpsRepository

logger = logging.getLogger(__name__)


class AISpendService:
    """Track cumulative AI spend and enforce soft/hard limits."""

    def __init__(self, settings: Settings, ops: OpsRepository) -> None:
        self.settings = settings
        self.ops = ops

    def is_paused(self) -> bool:
        state = self.ops.get_spend_state()
        return bool(int(state.get("ai_paused") or 0))

    def pause_status(self) -> dict[str, Any]:
        state = self.ops.get_spend_state()
        return {
            "ai_paused": bool(int(state.get("ai_paused") or 0)),
            "pause_reason": state.get("pause_reason"),
            "paused_at": state.get("paused_at"),
            "paused_by": state.get("paused_by"),
            "cumulative_cost_usd": float(state.get("cumulative_cost_usd") or 0),
            "cumulative_tokens": int(state.get("cumulative_tokens") or 0),
            "period_start": state.get("period_start"),
            "alert_threshold_usd": self.settings.ai_spend_alert_threshold_usd,
            "hard_limit_usd": self.settings.ai_spend_hard_limit_usd,
        }

    def set_paused(self, paused: bool, *, reason: str | None = None, by: str = "user") -> dict[str, Any]:
        now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        if paused:
            self.ops.update_spend_state(
                ai_paused=1,
                pause_reason=reason or "manual_pause",
                paused_at=now,
                paused_by=by,
            )
        else:
            self.ops.update_spend_state(
                ai_paused=0,
                pause_reason=None,
                paused_at=None,
                paused_by=None,
            )
        return self.pause_status()

    def record_usage(
        self,
        *,
        email_id: str | None,
        analysis_id: int | None,
        model: str | None,
        prompt_version: str | None,
        input_tokens: int | None,
        output_tokens: int | None,
        status: str,
        retry_count: int,
        error_message: str | None,
        duration_ms: int | None,
        counted_toward_spend: bool = True,
    ) -> dict[str, Any]:
        inp = input_tokens or 0
        out = output_tokens or 0
        total = inp + out
        cost = estimate_cost_usd(
            inp,
            out,
            model=model,
            pricing_map=self.settings.ai_model_pricing,
            default_input=self.settings.ai_price_input_usd_per_mtok,
            default_output=self.settings.ai_price_output_usd_per_mtok,
        )
        event_id = self.ops.insert_usage_event(
            {
                "email_id": email_id,
                "analysis_id": analysis_id,
                "model": model,
                "prompt_version": prompt_version,
                "input_tokens": inp,
                "output_tokens": out,
                "total_tokens": total,
                "estimated_cost_usd": cost,
                "status": status,
                "retry_count": retry_count,
                "error_message": (error_message or "")[:500] or None,
                "duration_ms": duration_ms,
                "counted_toward_spend": 1 if counted_toward_spend else 0,
            }
        )
        state = self.ops.get_spend_state()
        if counted_toward_spend and (inp or out):
            state = self.ops.add_spend(total, cost)
            self._maybe_alert_and_pause(state)
            state = self.ops.get_spend_state()
        return {
            "event_id": event_id,
            "estimated_cost_usd": cost,
            "spend_state": state,
            "formatted_cost": format_cost_usd(cost),
        }

    def _maybe_alert_and_pause(self, state: dict[str, Any]) -> None:
        cost = float(state.get("cumulative_cost_usd") or 0)
        tokens = int(state.get("cumulative_tokens") or 0)
        hard = self.settings.ai_spend_hard_limit_usd
        soft = self.settings.ai_spend_alert_threshold_usd

        if hard > 0 and cost >= hard and not bool(int(state.get("ai_paused") or 0)):
            logger.error(
                "AI hard spend limit reached: cost=%s limit=%s — pausing AI",
                format_cost_usd(cost),
                format_cost_usd(hard),
            )
            self.set_paused(
                True,
                reason=f"hard_limit_{hard}",
                by="system_hard_limit",
            )
            self._send_alert(
                state,
                kind="hard_limit",
                cost=cost,
                tokens=tokens,
            )
            return

        if soft > 0 and cost >= soft:
            period_key = f"soft_{soft}_{state.get('period_start')}"
            if state.get("alert_period_key") == period_key:
                return
            if not self._cooldown_elapsed(state.get("alert_sent_at")):
                return
            self._send_alert(state, kind="soft_threshold", cost=cost, tokens=tokens)
            now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            self.ops.update_spend_state(alert_sent_at=now, alert_period_key=period_key)

    def _cooldown_elapsed(self, alert_sent_at: str | None) -> bool:
        if not alert_sent_at:
            return True
        try:
            sent = datetime.fromisoformat(alert_sent_at.replace("Z", "+00:00"))
            if sent.tzinfo is None:
                sent = sent.replace(tzinfo=timezone.utc)
        except ValueError:
            return True
        hours = max(1, self.settings.ai_spend_alert_cooldown_hours)
        return datetime.now(timezone.utc) >= sent + timedelta(hours=hours)

    def _send_alert(
        self,
        state: dict[str, Any],
        *,
        kind: str,
        cost: float,
        tokens: int,
    ) -> None:
        to_addr = self.settings.ai_spend_alert_email
        if not to_addr:
            logger.warning(
                "AI spend %s crossed but AI_SPEND_ALERT_EMAIL is not set (cost=%s)",
                kind,
                format_cost_usd(cost),
            )
            return
        subject = (
            f"[AI Spend Alert] {kind.replace('_', ' ').title()} — "
            f"{format_cost_usd(cost)}"
        )
        body = (
            f"AI spending safeguard triggered ({kind}).\n\n"
            f"Estimated spend: {format_cost_usd(cost)}\n"
            f"Soft alert threshold: {format_cost_usd(self.settings.ai_spend_alert_threshold_usd)}\n"
            f"Hard limit: {format_cost_usd(self.settings.ai_spend_hard_limit_usd)}\n"
            f"Tokens consumed (period): {tokens}\n"
            f"Model in use: {self.settings.claude_model}\n"
            f"Period start: {state.get('period_start')}\n\n"
            f"These figures are ESTIMATES only, not Anthropic invoices.\n"
            f"If this was a hard limit, AI processing is paused until resumed in Settings.\n"
        )
        try:
            from app.email.outlook_send import send_simple_email

            send_simple_email(to_addr, subject, body)
            logger.info("AI spend alert email sent to %s (%s)", to_addr, kind)
        except Exception as exc:
            logger.error("Failed to send AI spend alert email: %s", exc)
