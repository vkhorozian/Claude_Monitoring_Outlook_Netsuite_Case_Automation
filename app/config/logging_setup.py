"""Logging configuration for the application."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

_SAFE_NAME = re.compile(r"[^A-Za-z0-9_-]+")


def setup_logging(log_dir: Path, log_level: str = "INFO", *, name: str) -> None:
    """Configure application logging with console and rotating file handlers.

    Each process should pass a distinct ``name`` (e.g. ingest, web, ai_worker)
    so Windows multi-process rotation does not contend on a shared ``app.log``.
    """
    safe_name = _SAFE_NAME.sub("_", (name or "").strip()).strip("_") or "app"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{safe_name}.log"

    level = getattr(logging, log_level.upper(), logging.INFO)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Avoid duplicate handlers if setup_logging is called more than once.
    if root_logger.handlers:
        root_logger.handlers.clear()

    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    logging.getLogger(__name__).debug("Logging initialized: level=%s file=%s", log_level, log_file)
