"""Dashboard statistics service."""

from __future__ import annotations

from app.config.settings import Settings
from app.database.query_builder import EmailQueryParams
from app.database.repository import EmailRepository


class StatsService:
    """Provides dashboard statistics and recent emails."""

    def __init__(self, repository: EmailRepository, settings: Settings) -> None:
        self._repository = repository
        self._settings = settings

    def get_folder_options(self) -> list[str]:
        """Return monitored and ingested folders for dashboard filtering."""
        folders = set(self._repository.get_distinct_values("folder"))
        for entry in self._settings.monitored_folders:
            if entry.folder:
                folders.add(entry.folder)
        return sorted(folders, key=str.casefold)

    def get_dashboard_stats(self, folder: str | None = None) -> dict:
        """Return statistics for the dashboard."""
        stats = self._repository.get_stats(folder=folder)
        stats["monitored_folder_count"] = len(self._settings.monitored_folders)
        return stats

    def get_recent_emails(self, limit: int = 10, folder: str | None = None) -> list:
        """Return the most recent emails for the dashboard."""
        params = EmailQueryParams(page=1, page_size=limit, folder=folder)
        return [row.email for row in self._repository.search(params)]
