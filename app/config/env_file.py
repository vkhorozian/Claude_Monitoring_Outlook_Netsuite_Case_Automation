"""Update keys in a .env file without dropping comments or unrelated values."""

from __future__ import annotations

from pathlib import Path


def format_env_value(value: str) -> str:
    """Return a .env-safe value, quoting when spaces or JSON would break parsing."""
    if not value:
        return '""'
    needs_quotes = (
        value[0] in "[{"
        or any(ch.isspace() for ch in value)
        or "#" in value
        or '"' in value
        or "'" in value
        or "\\" in value
    )
    if not needs_quotes:
        return value
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def upsert_env_values(path: Path, updates: dict[str, str]) -> None:
    """Set or replace keys in a .env file, preserving comments and other keys."""
    remaining = dict(updates)
    lines: list[str] = []
    if path.exists():
        raw = path.read_text(encoding="utf-8")
        lines = raw.splitlines(keepends=True)

    new_lines: list[str] = []
    for line in lines:
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            new_lines.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in remaining:
            ending = "\n" if line.endswith("\n") else ""
            new_lines.append(f"{key}={format_env_value(remaining.pop(key))}{ending}")
        else:
            new_lines.append(line)

    if remaining:
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines[-1] += "\n"
        if new_lines and new_lines[-1].strip():
            new_lines.append("\n")
        for key, value in remaining.items():
            new_lines.append(f"{key}={format_env_value(value)}\n")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(new_lines), encoding="utf-8")
