"""Tests for in-process ingestion settings reload (no process spawn)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from app.config.settings import MonitoredFolder, Settings
from app.services.ingestion_service import IngestionService
import app.services.ingestion_process as ip


def _service(tmp_path: Path) -> IngestionService:
    db_path = tmp_path / "data" / "emails.db"
    log_dir = tmp_path / "logs"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        monitored_folders=[MonitoredFolder("", "Inbox")],
        polling_interval_seconds=30,
        sqlite_db_path=db_path,
        log_dir=log_dir,
        log_level="INFO",
    )
    service = IngestionService(
        settings=settings,
        provider=MagicMock(),
        repository=MagicMock(),
    )
    service._boot_db_path = db_path.resolve()
    service._boot_log_dir = log_dir.resolve()
    return service


def test_reload_applies_folders_and_interval(tmp_path, monkeypatch):
    monkeypatch.setattr(ip, "PROJECT_ROOT", tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    service = _service(tmp_path)
    ip.reload_marker_path().write_text("1", encoding="utf-8")

    new_settings = Settings(
        monitored_folders=[
            MonitoredFolder("", "Inbox"),
            MonitoredFolder("", "Plugout Support"),
        ],
        polling_interval_seconds=15,
        sqlite_db_path=service.settings.sqlite_db_path,
        log_dir=service.settings.log_dir,
        log_level="WARNING",
    )
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls, env_file=None: new_settings))

    handled = service._try_reload_settings()
    assert handled is True
    assert service.settings.polling_interval_seconds == 15
    assert [f.folder for f in service.settings.monitored_folders] == [
        "Inbox",
        "Plugout Support",
    ]
    assert not ip.reload_marker_path().exists()
    status = ip.read_reload_status()
    assert status is not None
    assert status["status"] == ip.STATUS_APPLIED


def test_reload_rejects_db_path_change(tmp_path, monkeypatch):
    monkeypatch.setattr(ip, "PROJECT_ROOT", tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    service = _service(tmp_path)
    original_folders = list(service.settings.monitored_folders)
    ip.reload_marker_path().write_text("1", encoding="utf-8")

    new_settings = Settings(
        monitored_folders=[MonitoredFolder("", "Other")],
        polling_interval_seconds=10,
        sqlite_db_path=tmp_path / "data" / "other.db",
        log_dir=service.settings.log_dir,
        log_level="INFO",
    )
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls, env_file=None: new_settings))

    handled = service._try_reload_settings()
    assert handled is True
    assert service.settings.monitored_folders == original_folders
    assert service.settings.polling_interval_seconds == 30
    assert not ip.reload_marker_path().exists()
    status = ip.read_reload_status()
    assert status is not None
    assert status["status"] == ip.STATUS_FAILED
    assert "start.bat" in status["message"]
