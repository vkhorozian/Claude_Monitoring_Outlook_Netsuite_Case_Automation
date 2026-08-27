"""Pricing helpers for estimated AI spend (not billing invoices)."""

from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

# Default list rates USD per million tokens (estimates only).
DEFAULT_MODEL_PRICING: dict[str, dict[str, float]] = {
    "claude-haiku-4-5-20251001": {"input": 1.0, "output": 5.0},
    "claude-haiku-4-5": {"input": 1.0, "output": 5.0},
    "claude-sonnet-4-5-20250929": {"input": 3.0, "output": 15.0},
    "claude-sonnet-4-6": {"input": 3.0, "output": 15.0},
    "claude-sonnet-5": {"input": 3.0, "output": 15.0},
    "claude-opus-4-5-20251101": {"input": 15.0, "output": 75.0},
    "claude-opus-4-6": {"input": 15.0, "output": 75.0},
    "claude-opus-4-7": {"input": 15.0, "output": 75.0},
    "claude-opus-4-8": {"input": 15.0, "output": 75.0},
    "claude-opus-5": {"input": 15.0, "output": 75.0},
}

FALLBACK_INPUT_USD_PER_MTOK = 1.0
FALLBACK_OUTPUT_USD_PER_MTOK = 5.0


def parse_model_pricing_json(raw: str | None) -> dict[str, dict[str, float]]:
    """Parse AI_MODEL_PRICING_JSON into {model: {input, output}}."""
    if not raw or not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning("Invalid AI_MODEL_PRICING_JSON: %s", exc)
        return {}
    if not isinstance(data, dict):
        return {}
    result: dict[str, dict[str, float]] = {}
    for model, rates in data.items():
        if not isinstance(rates, dict):
            continue
        try:
            result[str(model)] = {
                "input": float(rates.get("input", FALLBACK_INPUT_USD_PER_MTOK)),
                "output": float(rates.get("output", FALLBACK_OUTPUT_USD_PER_MTOK)),
            }
        except (TypeError, ValueError):
            continue
    return result


def resolve_rates(
    model: str | None,
    *,
    pricing_map: dict[str, dict[str, float]] | None = None,
    default_input: float = FALLBACK_INPUT_USD_PER_MTOK,
    default_output: float = FALLBACK_OUTPUT_USD_PER_MTOK,
) -> tuple[float, float]:
    """Return (input_usd_per_mtok, output_usd_per_mtok) for a model."""
    merged = dict(DEFAULT_MODEL_PRICING)
    if pricing_map:
        merged.update(pricing_map)
    if model and model in merged:
        rates = merged[model]
        return float(rates["input"]), float(rates["output"])
    # Prefix / alias match
    if model:
        for key, rates in merged.items():
            if model.startswith(key) or key.startswith(model):
                return float(rates["input"]), float(rates["output"])
    return default_input, default_output


def estimate_cost_usd(
    input_tokens: int | None,
    output_tokens: int | None,
    *,
    model: str | None = None,
    pricing_map: dict[str, dict[str, float]] | None = None,
    default_input: float = FALLBACK_INPUT_USD_PER_MTOK,
    default_output: float = FALLBACK_OUTPUT_USD_PER_MTOK,
) -> float:
    """Estimated USD cost from token counts and model pricing."""
    inp_rate, out_rate = resolve_rates(
        model,
        pricing_map=pricing_map,
        default_input=default_input,
        default_output=default_output,
    )
    inp = input_tokens or 0
    out = output_tokens or 0
    return (inp / 1_000_000) * inp_rate + (out / 1_000_000) * out_rate


def format_cost_usd(usd: float) -> str:
    if usd < 0.01:
        return f"${usd:.4f}"
    return f"${usd:.3f}"


def pricing_snapshot_for_settings(settings: Any) -> dict[str, Any]:
    """Safe summary for Settings/UI (no secrets)."""
    return {
        "default_input_usd_per_mtok": getattr(
            settings, "ai_price_input_usd_per_mtok", FALLBACK_INPUT_USD_PER_MTOK
        ),
        "default_output_usd_per_mtok": getattr(
            settings, "ai_price_output_usd_per_mtok", FALLBACK_OUTPUT_USD_PER_MTOK
        ),
        "model_overrides": getattr(settings, "ai_model_pricing", {}) or {},
        "note": "Estimates only — not Anthropic invoices.",
    }
