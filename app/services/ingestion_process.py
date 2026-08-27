"""Manage the Outlook ingestion process lifecycle (PID/ready markers + Windows restart)."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config.settings import PROJECT_ROOT

logger = logging.getLogger(__name__)

STATUS_STOPPED = "stopped"
STATUS_STOPPING = "stopping"
STATUS_STARTING = "starting"
STATUS_READY = "ready"
STATUS_FAILED = "failed"
STATUS_APPLYING = "applying"
STATUS_APPLIED = "applied"
STATUS_NOT_RUNNING = "not_running"

NOT_RUNNING_SAVE_MESSAGE = "Settings saved. Start start.bat to apply."
RELOAD_UI_STATUSES = {STATUS_APPLYING, STATUS_APPLIED, STATUS_FAILED}

_STOP_WAIT_SECONDS = 15.0
_START_PID_WAIT_SECONDS = 20.0
_POLL_INTERVAL = 0.25

# Module-level phase while the web API is orchestrating a restart.
_restart_phase: str | None = None
_restart_message: str = ""


def pid_path() -> Path:
    return PROJECT_ROOT / "data" / "ingestion.pid"


def ready_path() -> Path:
    return PROJECT_ROOT / "data" / "ingestion.ready"


def reload_marker_path() -> Path:
    return PROJECT_ROOT / "data" / "ingestion.reload"


def reload_status_path() -> Path:
    return PROJECT_ROOT / "data" / "ingestion-reload-status.json"


def _ensure_data_dir() -> None:
    pid_path().parent.mkdir(parents=True, exist_ok=True)


def read_pid() -> int | None:
    path = pid_path()
    if not path.exists():
        return None
    try:
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            return None
        return int(text)
    except (OSError, ValueError):
        return None


def write_pid(pid: int | None = None) -> None:
    """Write this process's PID (or the given pid) to the PID file."""
    _ensure_data_dir()
    value = os.getpid() if pid is None else int(pid)
    pid_path().write_text(str(value), encoding="utf-8")
    logger.info("Wrote ingestion PID file: %s", value)


def write_ready() -> None:
    """Mark ingestion as ready (Outlook connected / monitoring starting)."""
    _ensure_data_dir()
    # Ready file content is the owning PID for clarity.
    ready_path().write_text(str(os.getpid()), encoding="utf-8")
    logger.info("Wrote ingestion ready marker (pid=%s)", os.getpid())


def clear_owned_markers(expected_pid: int | None = None) -> bool:
    """
    Remove PID/ready files only if ingestion.pid still equals expected_pid.

    expected_pid defaults to this process's PID (for shutdown cleanup).
    Returns True if markers were cleared (or already absent while owned).
    """
    owner = os.getpid() if expected_pid is None else int(expected_pid)
    current = read_pid()
    if current is None:
        # No PID file — only remove a stray ready file if it names us.
        ready = ready_path()
        if ready.exists():
            try:
                ready_owner = int(ready.read_text(encoding="utf-8").strip() or "0")
            except (OSError, ValueError):
                ready_owner = None
            if ready_owner == owner:
                try:
                    ready.unlink(missing_ok=True)
                except OSError as exc:
                    logger.warning("Could not remove ready marker: %s", exc)
        return True

    if current != owner:
        logger.info(
            "Skipping marker cleanup: pid file has %s, expected %s (ownership race protection)",
            current,
            owner,
        )
        return False

    cleared = True
    for path in (ready_path(), pid_path()):
        try:
            if path.exists():
                # Re-check ownership immediately before delete.
                again = read_pid()
                if again is not None and again != owner:
                    logger.info(
                        "Aborting marker cleanup: pid changed to %s during clear",
                        again,
                    )
                    return False
                path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Could not remove %s: %s", path, exc)
            cleared = False
    if cleared:
        logger.info("Cleared owned ingestion markers for pid=%s", owner)
    return cleared


def is_process_alive(pid: int) -> bool:
    """Windows-aware process existence check (primary: OpenProcess)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        return _windows_process_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _windows_process_alive(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, wintypes.DWORD(pid))
    if not handle:
        return False
    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return False
        return exit_code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def write_reload_status(status: str, message: str) -> None:
    """Write the reload-status JSON the Settings UI polls."""
    _ensure_data_dir()
    payload = {
        "status": status,
        "message": message,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    reload_status_path().write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )


def read_reload_status() -> dict | None:
    path = reload_status_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def clear_reload_marker() -> None:
    try:
        reload_marker_path().unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not remove reload marker: %s", exc)


def reload_requested() -> bool:
    return reload_marker_path().exists()


def ingestion_is_running() -> bool:
    pid = read_pid()
    return bool(
        pid is not None
        and is_process_alive(pid)
        and process_looks_like_ingestion(pid)
    )


def request_settings_reload() -> SettingsReloadResult:
    """Signal a running ingestion process to reload .env. Never spawns a process."""
    pid = read_pid()
    running = ingestion_is_running()
    if not running:
        write_reload_status(STATUS_NOT_RUNNING, NOT_RUNNING_SAVE_MESSAGE)
        logger.info("Settings saved; ingestion is not running — not writing reload marker")
        return SettingsReloadResult(
            status=STATUS_NOT_RUNNING,
            message=NOT_RUNNING_SAVE_MESSAGE,
            ingestion_running=False,
            pid=pid,
        )

    _ensure_data_dir()
    write_reload_status(STATUS_APPLYING, "Settings saved. Applying changes...")
    reload_marker_path().write_text(
        datetime.now(timezone.utc).isoformat(),
        encoding="utf-8",
    )
    logger.info("Wrote ingestion reload marker for pid=%s", pid)
    return SettingsReloadResult(
        status=STATUS_APPLYING,
        message="Settings saved. Applying changes...",
        ingestion_running=True,
        pid=pid,
    )


def process_looks_like_ingestion(pid: int) -> bool:
    """Best-effort check that the PID is a Python process for app.main."""
    if not is_process_alive(pid):
        return False
    if sys.platform != "win32":
        return True
    cmdline = _windows_command_line(pid)
    if not cmdline:
        # If we cannot read the command line, treat a live PID as plausible.
        return True
    lower = cmdline.lower()
    return "app.main" in lower or ("python" in lower and "outlook" in lower)


def _windows_command_line(pid: int) -> str | None:
    try:
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"(Get-CimInstance Win32_Process -Filter \"ProcessId={pid}\").CommandLine",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    line = (completed.stdout or "").strip()
    return line or None


def _terminate_windows(pid: int, force: bool = False) -> None:
    args = ["taskkill", "/PID", str(pid)]
    if force:
        args.append("/F")
    try:
        subprocess.run(args, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("taskkill failed for pid=%s force=%s: %s", pid, force, exc)


def stop_process(pid: int, wait_seconds: float = _STOP_WAIT_SECONDS) -> bool:
    """Gracefully stop a process, then force-kill after timeout. Returns True if gone."""
    if not is_process_alive(pid):
        return True

    logger.info("Stopping ingestion process pid=%s", pid)
    if sys.platform == "win32":
        _terminate_windows(pid, force=False)
    else:
        try:
            os.kill(pid, 15)
        except OSError as exc:
            logger.warning("SIGTERM failed for pid=%s: %s", pid, exc)

    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if not is_process_alive(pid):
            return True
        time.sleep(_POLL_INTERVAL)

    logger.warning("Force-terminating ingestion process pid=%s", pid)
    if sys.platform == "win32":
        _terminate_windows(pid, force=True)
    else:
        try:
            os.kill(pid, 9)
        except OSError as exc:
            logger.warning("SIGKILL failed for pid=%s: %s", pid, exc)

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if not is_process_alive(pid):
            return True
        time.sleep(_POLL_INTERVAL)
    return not is_process_alive(pid)


def python_executable() -> Path:
    venv_python = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
    if venv_python.exists():
        return venv_python
    return Path(sys.executable)


def start_ingestion_process() -> subprocess.Popen | None:
    """Spawn a new ingestion process in a new console (Windows)."""
    python = str(python_executable())
    cmd = [python, "-m", "app.main"]
    logger.info("Starting ingestion: %s (cwd=%s)", " ".join(cmd), PROJECT_ROOT)

    kwargs: dict = {
        "cwd": str(PROJECT_ROOT),
        "close_fds": False,
    }
    if sys.platform == "win32":
        # CREATE_NEW_CONSOLE = 0x00000010
        kwargs["creationflags"] = 0x00000010
    try:
        return subprocess.Popen(cmd, **kwargs)
    except OSError as exc:
        logger.error("Failed to start ingestion process: %s", exc)
        return None


@dataclass
class SettingsReloadResult:
    status: str
    message: str
    ingestion_running: bool = False
    pid: int | None = None
    restarting: bool = False

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "message": self.message,
            "ingestion_running": self.ingestion_running,
            "pid": self.pid,
            "restarting": self.restarting,
        }


@dataclass
class IngestionStatus:
    status: str
    pid: int | None
    message: str
    running: bool = False

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "pid": self.pid,
            "message": self.message,
            "running": self.running,
        }


def get_ingestion_status() -> IngestionStatus:
    """Return current ingestion status for the UI."""
    global _restart_phase, _restart_message

    if _restart_phase == STATUS_STOPPING:
        return IngestionStatus(
            status=STATUS_STOPPING,
            pid=read_pid(),
            message=_restart_message or "Stopping ingestion…",
            running=False,
        )
    if _restart_phase == STATUS_STARTING:
        pid = read_pid()
        if ready_path().exists() and pid and is_process_alive(pid):
            _restart_phase = None
            _restart_message = ""
            return IngestionStatus(
                status=STATUS_READY,
                pid=pid,
                message="Ingestion is ready",
                running=True,
            )
        return IngestionStatus(
            status=STATUS_STARTING,
            pid=pid,
            message=_restart_message or "Starting ingestion…",
            running=False,
        )
    if _restart_phase == STATUS_FAILED:
        return IngestionStatus(
            status=STATUS_FAILED,
            pid=read_pid(),
            message=_restart_message or "Ingestion restart failed",
            running=False,
        )

    pid = read_pid()
    running = bool(
        pid is not None
        and is_process_alive(pid)
        and process_looks_like_ingestion(pid)
    )
    reload = read_reload_status()
    if reload and reload.get("status") in RELOAD_UI_STATUSES:
        return IngestionStatus(
            status=str(reload.get("status")),
            pid=pid,
            message=str(reload.get("message") or ""),
            running=running,
        )

    if pid is None:
        return IngestionStatus(
            status=STATUS_STOPPED,
            pid=None,
            message="Ingestion is not running",
            running=False,
        )

    if not is_process_alive(pid) or not process_looks_like_ingestion(pid):
        return IngestionStatus(
            status=STATUS_STOPPED,
            pid=pid,
            message="Ingestion PID is stale or not running",
            running=False,
        )

    if ready_path().exists():
        return IngestionStatus(
            status=STATUS_READY,
            pid=pid,
            message="Ingestion is ready",
            running=True,
        )

    return IngestionStatus(
        status=STATUS_STARTING,
        pid=pid,
        message="Ingestion process is starting…",
        running=False,
    )


@dataclass
class RestartResult:
    restarting: bool
    status: str
    message: str
    ingestion_running: bool = False
    pid: int | None = None

    def to_dict(self) -> dict:
        return {
            "restarting": self.restarting,
            "status": self.status,
            "message": self.message,
            "ingestion_running": self.ingestion_running,
            "pid": self.pid,
        }


def restart_ingestion() -> RestartResult:
    """
    Stop the tracked ingestion process if running, then start a new one.

    Missing/not-running PID is not an error — we still spawn a new process.
    Does not wait for ready; the UI polls get_ingestion_status().
    """
    global _restart_phase, _restart_message

    old_pid = read_pid()
    was_running = bool(
        old_pid
        and is_process_alive(old_pid)
        and process_looks_like_ingestion(old_pid)
    )

    if was_running and old_pid is not None:
        _restart_phase = STATUS_STOPPING
        _restart_message = "Stopping existing ingestion process…"
        stopped = stop_process(old_pid)
        if not stopped:
            _restart_phase = STATUS_FAILED
            _restart_message = (
                "Could not stop the existing ingestion process. "
                "Close its console and run start.bat manually."
            )
            return RestartResult(
                restarting=False,
                status=STATUS_FAILED,
                message=_restart_message,
                ingestion_running=True,
                pid=old_pid,
            )
        # Clear markers only if they still name the old process.
        clear_owned_markers(expected_pid=old_pid)
    elif old_pid is not None and not is_process_alive(old_pid):
        # Stale PID file for a dead process — safe to clear if unchanged.
        clear_owned_markers(expected_pid=old_pid)

    _restart_phase = STATUS_STARTING
    _restart_message = "Starting ingestion…"

    # Remember PIDs that existed before spawn so we can detect a new claim.
    before_pid = read_pid()

    proc = start_ingestion_process()
    if proc is None:
        _restart_phase = STATUS_FAILED
        _restart_message = (
            "Settings were saved, but ingestion could not be started. "
            "Run start.bat manually."
        )
        return RestartResult(
            restarting=False,
            status=STATUS_FAILED,
            message=_restart_message,
            ingestion_running=False,
            pid=None,
        )

    # Wait briefly for the new process to write its PID file.
    deadline = time.monotonic() + _START_PID_WAIT_SECONDS
    new_pid: int | None = None
    while time.monotonic() < deadline:
        candidate = read_pid()
        if candidate is not None and candidate != before_pid and is_process_alive(candidate):
            new_pid = candidate
            break
        if proc.poll() is not None:
            break
        time.sleep(_POLL_INTERVAL)

    if new_pid is None and is_process_alive(proc.pid):
        # Process started but has not rewritten PID yet — still treat as starting.
        new_pid = proc.pid

    if new_pid is None or not is_process_alive(new_pid):
        _restart_phase = STATUS_FAILED
        _restart_message = (
            "Settings were saved, but ingestion did not stay running. "
            "Run start.bat manually."
        )
        return RestartResult(
            restarting=False,
            status=STATUS_FAILED,
            message=_restart_message,
            ingestion_running=False,
            pid=None,
        )

    _restart_message = "Settings saved. Restarting ingestion…"
    return RestartResult(
        restarting=True,
        status=STATUS_STARTING,
        message=_restart_message,
        ingestion_running=False,
        pid=new_pid,
    )
