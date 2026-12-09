from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config import settings


def setup_logging() -> logging.Logger:
    """Configure console + rotating application and error log files."""
    settings.ensure_directories()
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    root_logger.handlers.clear()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    app_log_file = settings.logs_dir / "bot.log"
    file_handler = RotatingFileHandler(
        app_log_file, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setLevel(log_level)
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    error_log_file = settings.logs_dir / "errors.log"
    error_handler = RotatingFileHandler(
        error_log_file, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)
    root_logger.addHandler(error_handler)

    # Reduce noise from third-party libraries
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.INFO)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    return logging.getLogger("superbot")


def read_recent_errors(max_lines: int = 40) -> str:
    """Read tail lines from logs/errors.log for admin error inspection."""
    err_path: Path = settings.logs_dir / "errors.log"
    if not err_path.exists():
        return "No error log file recorded yet."
    try:
        lines = err_path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not lines:
            return "Error log is currently empty."
        return "\n".join(lines[-max_lines:])
    except Exception as exc:
        return f"Unable to read error log: {exc}"


logger = setup_logging()
