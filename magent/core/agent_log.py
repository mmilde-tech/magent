# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from magent import config
from magent.config import STATE_DIR

_LOGGER: logging.Logger | None = None
_AUDIT_LOGGER: logging.Logger | None = None


def _logs_dir() -> Path:
    d = STATE_DIR / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def agent_logger() -> logging.Logger:
    global _LOGGER
    if _LOGGER is not None:
        return _LOGGER
    logger = logging.getLogger("magent")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            _logs_dir() / "magent.log",
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        )
        logger.addHandler(handler)
    _LOGGER = logger
    return logger


def _audit_logger() -> logging.Logger:
    global _AUDIT_LOGGER
    if _AUDIT_LOGGER is not None:
        return _AUDIT_LOGGER
    logger = logging.getLogger("magent.audit")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers and config.AUDIT_LOG_ENABLED:
        handler = RotatingFileHandler(
            _logs_dir() / "magent-audit.jsonl",
            maxBytes=2_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    _AUDIT_LOGGER = logger
    return logger


def log_event(message: str, *, level: int = logging.INFO) -> None:
    agent_logger().log(level, message)


def log_audit(event: str, **fields: Any) -> None:
    if not config.AUDIT_LOG_ENABLED:
        return
    payload = {"event": event, **fields}
    try:
        line = json.dumps(payload, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        line = json.dumps({"event": event, "error": "audit_serialize_failed"})
    _audit_logger().info(line)