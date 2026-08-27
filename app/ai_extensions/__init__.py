"""Optional AI extensions — separate from core app/ai pipeline."""

from app.ai_extensions.hooks import on_analysis_complete, prepare_system_prompt

__all__ = ["prepare_system_prompt", "on_analysis_complete"]
