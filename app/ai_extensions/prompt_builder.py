"""Load included prompt fragments and approved memory."""

from __future__ import annotations

from pathlib import Path

from app.ai_extensions.config import PROMPTS_DIR, ExtensionsConfig


def _read_include(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def load_approved_memory(config: ExtensionsConfig) -> str:
    """Return bullet list of approved org-specific rules for prompt injection."""
    path = config.approved_memory_path
    if not path.exists():
        return ""

    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
        if len(lines) >= config.max_memory_lines:
            break

    if not lines:
        return ""
    return "ORG-SPECIFIC RULES (follow when applicable):\n" + "\n".join(
        f"- {line}" for line in lines
    )


def build_augmented_system_prompt(base_system_prompt: str, config: ExtensionsConfig) -> str:
    """Append extension includes and approved memory to the core system prompt."""
    overlay = _read_include(PROMPTS_DIR / "system_overlay.txt")
    schema_ext = _read_include(PROMPTS_DIR / "schema_extension.txt")
    memory = load_approved_memory(config)

    parts = [base_system_prompt]
    if overlay:
        parts.append(overlay)
    if schema_ext:
        parts.append("ADDITIONAL JSON FIELDS (include in the same root object):\n" + schema_ext)
    if memory:
        parts.append(memory)
    return "\n\n".join(parts)
