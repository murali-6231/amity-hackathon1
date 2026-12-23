"""Isolated rotating file logger for CASEWEAVE v2 operational diagnostics."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from ..config import LOGS_DIR, ensure_directories


def get_v2_logger() -> logging.Logger:
    ensure_directories()
    logger = logging.getLogger("caseweave_v2")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    log_path = LOGS_DIR / "caseweave_v2.log"
    handler = RotatingFileHandler(log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    return logger
