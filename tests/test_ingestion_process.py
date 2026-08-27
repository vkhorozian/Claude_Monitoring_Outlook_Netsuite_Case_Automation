"""Tests for ingestion process control (PID/ready markers and restart)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import app.services.ingestion_process as ip


@pytest.fixture
def marker_paths(tmp_path, monkeypatch):
    """Point PID/ready files at a temp data directory."""
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(ip, "PROJECT_ROOT", tmp_path)
    # Reset restart orchestration state between tests.
    ip._restart_phase = None
    ip._restart_message = ""
    yield tmp_path
    ip._restart_phase = None
    ip._restart_message = ""


def test_write_read_clear_pid_and_ready(marker_paths):
    ip.write_pid(12345)
    assert ip.read_pid() == 12345
    assert ip.pid_path().exists()

    ip.ready_path().write_text("12345", encoding="utf-8")
    assert ip.ready_path().exists()

    assert ip.clear_owned_markers(expected_pid=12345) is True
    assert not ip.pid_path().exists()
    assert not ip.ready_path().exists()


def test_clear_owned_markers_skips_other_owner(marker_paths):
    """Old process must not delete markers claimed by a newer process."""
    ip.write_pid(200)
    ip.ready_path().write_text("200", encoding="utf-8")

    assert ip.clear_owned_markers(expected_pid=100) is False
    assert ip.read_pid() == 200
    assert ip.ready_path().exists()


def test_status_stopped_when_files_absent(marker_paths):
    status = ip.get_ingestion_status()
    assert status.status == ip.STATUS_STOPPED
    assert status.running is False
    assert status.pid is None


def test_status_ready_when_alive_and_ready(marker_paths, monkeypatch):
    ip.write_pid(4242)
    ip.ready_path().write_text("4242", encoding="utf-8")
    monkeypatch.setattr(ip, "is_process_alive", lambda pid: pid == 4242)
    monkeypatch.setattr(ip, "process_looks_like_ingestion", lambda pid: True)

    status = ip.get_ingestion_status()
    assert status.status == ip.STATUS_READY
    assert status.running is True
    assert status.pid == 4242


def test_status_starting_when_pid_without_ready(marker_paths, monkeypatch):
    ip.write_pid(4242)
    monkeypatch.setattr(ip, "is_process_alive", lambda pid: pid == 4242)
    monkeypatch.setattr(ip, "process_looks_like_ingestion", lambda pid: True)

    status = ip.get_ingestion_status()
    assert status.status == ip.STATUS_STARTING
    assert status.running is False


def test_restart_clears_only_when_old_pid_still_in_file(marker_paths, monkeypatch):
    """After stop, clear only if PID file still matches the stopped process."""
    ip.write_pid(100)
    ip.ready_path().write_text("100", encoding="utf-8")

    monkeypatch.setattr(ip, "is_process_alive", lambda pid: False)
    monkeypatch.setattr(ip, "process_looks_like_ingestion", lambda pid: True)

    # Stale dead PID path in restart_ingestion clears owned markers then starts.
    proc = MagicMock()
    proc.pid = 200
    proc.poll.return_value = None

    def fake_start():
        # New process claims the PID file immediately.
        ip.write_pid(200)
        return proc

    monkeypatch.setattr(ip, "start_ingestion_process", fake_start)
    # After start, "alive" only for 200.
    monkeypatch.setattr(ip, "is_process_alive", lambda pid: pid == 200)

    result = ip.restart_ingestion()
    assert result.restarting is True
    assert result.status == ip.STATUS_STARTING
    assert ip.read_pid() == 200


def test_restart_when_not_running_still_starts(marker_paths, monkeypatch):
    """No PID / not running is not an error — still spawn."""
    assert ip.read_pid() is None

    proc = MagicMock()
    proc.pid = 300
    proc.poll.return_value = None

    def fake_start():
        ip.write_pid(300)
        return proc

    monkeypatch.setattr(ip, "start_ingestion_process", fake_start)
    monkeypatch.setattr(ip, "is_process_alive", lambda pid: pid == 300)

    result = ip.restart_ingestion()
    assert result.restarting is True
    assert result.pid == 300
    assert ip.read_pid() == 300


def test_restart_stop_then_clear_old_pid_only(marker_paths, monkeypatch):
    ip.write_pid(100)
    calls = {"alive": True}

    def fake_alive(pid):
        if pid == 100:
            return calls["alive"]
        return pid == 200

    monkeypatch.setattr(ip, "is_process_alive", fake_alive)
    monkeypatch.setattr(ip, "process_looks_like_ingestion", lambda pid: True)

    def fake_stop(pid, wait_seconds=15.0):
        calls["alive"] = False
        return True

    monkeypatch.setattr(ip, "stop_process", fake_stop)

    proc = MagicMock()
    proc.pid = 200
    proc.poll.return_value = None

    def fake_start():
        # After clear of 100, new process writes 200.
        assert ip.read_pid() is None or ip.read_pid() == 100
        ip.write_pid(200)
        return proc

    monkeypatch.setattr(ip, "start_ingestion_process", fake_start)

    result = ip.restart_ingestion()
    assert result.restarting is True
    assert ip.read_pid() == 200
    assert not ip.ready_path().exists() or ip.ready_path().read_text() != "100"


def test_request_reload_when_not_running_does_not_spawn(marker_paths, monkeypatch):
    spawn_calls = []
    monkeypatch.setattr(
        ip, "start_ingestion_process", lambda: spawn_calls.append(True) or None
    )
    result = ip.request_settings_reload()
    assert result.status == ip.STATUS_NOT_RUNNING
    assert "start.bat" in result.message
    assert spawn_calls == []
    assert not ip.reload_marker_path().exists()
    status = ip.read_reload_status()
    assert status is not None
    assert status["status"] == ip.STATUS_NOT_RUNNING


def test_request_reload_when_running_writes_marker(marker_paths, monkeypatch):
    ip.write_pid(4242)
    monkeypatch.setattr(ip, "is_process_alive", lambda pid: pid == 4242)
    monkeypatch.setattr(ip, "process_looks_like_ingestion", lambda pid: True)

    spawn_calls = []
    monkeypatch.setattr(
        ip, "start_ingestion_process", lambda: spawn_calls.append(True) or None
    )
    result = ip.request_settings_reload()
    assert result.status == ip.STATUS_APPLYING
    assert result.ingestion_running is True
    assert spawn_calls == []
    assert ip.reload_marker_path().exists()
    status = ip.read_reload_status()
    assert status is not None
    assert status["status"] == ip.STATUS_APPLYING


def test_get_ingestion_status_prefers_reload_applied(marker_paths, monkeypatch):
    ip.write_pid(4242)
    ip.ready_path().write_text("4242", encoding="utf-8")
    monkeypatch.setattr(ip, "is_process_alive", lambda pid: pid == 4242)
    monkeypatch.setattr(ip, "process_looks_like_ingestion", lambda pid: True)
    ip.write_reload_status(ip.STATUS_APPLIED, "Ingestion settings applied")

    status = ip.get_ingestion_status()
    assert status.status == ip.STATUS_APPLIED
    assert status.running is True
    assert "applied" in status.message.lower()


def test_ownership_race_old_cleanup_after_new_claimed(marker_paths):
    """Simulate old ingest cleanup after new ingest already wrote markers."""
    # New process owns the files.
    ip.write_pid(200)
    ip.ready_path().write_text("200", encoding="utf-8")

    # Old process (100) tries to clean up — must leave files alone.
    assert ip.clear_owned_markers(expected_pid=100) is False
    assert ip.read_pid() == 200
    assert ip.ready_path().read_text(encoding="utf-8").strip() == "200"
