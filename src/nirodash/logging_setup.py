"""Rotating application log in %LOCALAPPDATA%\\NiroDash\\Logs."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

from .config import app_data_dir


def log_dir() -> Path:
    p = app_data_dir() / "Logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def setup_logging(level: int = logging.INFO) -> Path:
    path = log_dir() / "nirodash.log"
    root = logging.getLogger()
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(threadName)s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh.setLevel(logging.WARNING)
    root.addHandler(sh)
    logging.getLogger("bleak").setLevel(logging.INFO)
    return path
