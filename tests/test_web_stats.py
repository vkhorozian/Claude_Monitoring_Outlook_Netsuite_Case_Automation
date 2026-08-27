"""Tests for dashboard statistics service."""

from app.config.settings import MonitoredFolder, Settings
from app.web.services.stats_service import StatsService


def test_get_dashboard_stats(populated_repository):
    settings = Settings(
        monitored_folders=[
            __import__("app.config.settings", fromlist=["MonitoredFolder"]).MonitoredFolder(
                mailbox="", folder="Inbox"
            )
        ]
    )
    service = StatsService(populated_repository, settings)
    stats = service.get_dashboard_stats()
    assert stats["total"] == 4
    assert stats["unread"] >= 1
    assert stats["with_attachments"] >= 1
    assert stats["failures"] >= 1
    assert stats["monitored_folder_count"] == 1


def test_get_recent_emails(populated_repository):
    settings = Settings()
    service = StatsService(populated_repository, settings)
    recent = service.get_recent_emails(limit=3)
    assert len(recent) == 3
    for email in recent:
        assert email.email_id
        assert email.sender_name or email.sender_email
        assert email.subject


def test_get_dashboard_stats_filtered_by_folder(populated_repository):
    settings = Settings()
    service = StatsService(populated_repository, settings)
    all_stats = service.get_dashboard_stats()
    inbox_stats = service.get_dashboard_stats(folder="Inbox")
    sent_stats = service.get_dashboard_stats(folder="Sent Items")
    assert all_stats["total"] == 4
    assert inbox_stats["total"] >= 1
    assert sent_stats["total"] >= 1
    assert inbox_stats["total"] + sent_stats["total"] <= all_stats["total"]


def test_get_folder_options_includes_monitored(populated_repository):
    settings = Settings(
        monitored_folders=[MonitoredFolder(mailbox="", folder="Plugout Support")]
    )
    service = StatsService(populated_repository, settings)
    folders = service.get_folder_options()
    assert "Inbox" in folders
    assert "Plugout Support" in folders
