"""Configuration for optional AI extensions (kept separate from core settings)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.config.settings import PROJECT_ROOT, Settings


EXTENSIONS_ROOT = Path(__file__).resolve().parent
PROMPTS_DIR = EXTENSIONS_ROOT / "prompts"


@dataclass(frozen=True)
class ExtensionsConfig:
    enabled: bool
    data_dir: Path
    max_memory_lines: int

    @classmethod
    def from_settings(cls, settings: Settings) -> ExtensionsConfig:
        import os

        enabled = os.getenv("AI_EXTENSIONS_ENABLED", "false").lower() == "true"
        raw_dir = os.getenv("AI_EXTENSIONS_DIR", "data/ai-extensions").strip()
        data_dir = Path(raw_dir)
        if not data_dir.is_absolute():
            data_dir = PROJECT_ROOT / data_dir
        max_lines = int(os.getenv("AI_EXTENSIONS_MAX_MEMORY_LINES", "40"))
        return cls(enabled=enabled, data_dir=data_dir, max_memory_lines=max_lines)

    @property
    def case_files_dir(self) -> Path:
        return self.data_dir / "case-files"

    @property
    def memory_dir(self) -> Path:
        return self.data_dir / "prompt-memory"

    @property
    def candidates_path(self) -> Path:
        return self.memory_dir / "candidates.jsonl"

    @property
    def approved_memory_path(self) -> Path:
        return self.memory_dir / "approved.txt"
