"""Internal caps for AI spend settings (enforced silently in backend)."""

from __future__ import annotations

AI_SPEND_ALERT_THRESHOLD_MIN_USD = 0.0
AI_SPEND_ALERT_THRESHOLD_MAX_USD = 25.0
AI_SPEND_HARD_LIMIT_MIN_USD = 0.0
AI_SPEND_HARD_LIMIT_MAX_USD = 200.0

ALERT_THRESHOLD_PLACEHOLDER = "$0 – $25"
HARD_LIMIT_PLACEHOLDER = "$0 – $200"

AI_PRICE_INPUT_MIN_USD_PER_MTOK = 0.0
AI_PRICE_INPUT_MAX_USD_PER_MTOK = 10.0
AI_PRICE_OUTPUT_MIN_USD_PER_MTOK = 0.0
AI_PRICE_OUTPUT_MAX_USD_PER_MTOK = 20.0

PRICE_INPUT_PLACEHOLDER = "$0 – $10"
PRICE_OUTPUT_PLACEHOLDER = "$0 – $20"


def _coerce_float(value: object, *, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, str) and not value.strip():
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def clamp_spend_alert_threshold(value: object) -> float:
    amount = _coerce_float(value)
    return min(
        AI_SPEND_ALERT_THRESHOLD_MAX_USD,
        max(AI_SPEND_ALERT_THRESHOLD_MIN_USD, amount),
    )


def clamp_spend_hard_limit(value: object) -> float:
    amount = _coerce_float(value)
    return min(
        AI_SPEND_HARD_LIMIT_MAX_USD,
        max(AI_SPEND_HARD_LIMIT_MIN_USD, amount),
    )


def clamp_price_input_per_mtok(value: object) -> float:
    amount = _coerce_float(value)
    return min(
        AI_PRICE_INPUT_MAX_USD_PER_MTOK,
        max(AI_PRICE_INPUT_MIN_USD_PER_MTOK, amount),
    )


def clamp_price_output_per_mtok(value: object) -> float:
    amount = _coerce_float(value)
    return min(
        AI_PRICE_OUTPUT_MAX_USD_PER_MTOK,
        max(AI_PRICE_OUTPUT_MIN_USD_PER_MTOK, amount),
    )
