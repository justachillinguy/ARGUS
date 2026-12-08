"""Centralized structured logging with automatic secret/token redaction."""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import datetime, timezone

_SECRET_PATTERN = re.compile(
    r"(?i)(bearer\s+[A-Za-z0-9._~+/=-]+|(?:api[_-]?key|token|secret|password|auth[_-]?key)\s*[=:]\s*[^\s,;\"']+)"
)


def redact_sensitive(text: str) -> str:
    """Mask bearer tokens and key/secret/password assignments before log emission."""
    if not text:
        return text
    return _SECRET_PATTERN.sub("[REDACTED]", text)


class _SecretRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_sensitive(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: redact_sensitive(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive(a) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


class _StructuredJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact_sensitive(record.getMessage()),
        }
        extra_fields = getattr(record, "structured", None)
        if isinstance(extra_fields, dict):
            for key, value in extra_fields.items():
                payload[key] = redact_sensitive(value) if isinstance(value, str) else value
        if record.exc_info:
            payload["exc"] = redact_sensitive(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


_CONFIGURED = False


def configure_logging() -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return
    level_name = os.environ.get("ARGUS_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    root = logging.getLogger("argus")
    root.setLevel(level)
    root.propagate = False
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(_StructuredJsonFormatter())
        handler.addFilter(_SecretRedactionFilter())
        root.addHandler(handler)
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(name if name.startswith("argus") else f"argus.{name}")
