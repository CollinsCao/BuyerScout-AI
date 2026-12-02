"""JSON logging with secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import TextIO

from app.core.config import Settings

_BEARER = re.compile(r"(?i)\bBearer\s+\S+")
_DATABASE_PASSWORD = re.compile(r"(?i)((?:postgresql|postgres)(?:\+\w+)?://[^:\s/]+:)([^@\s]+)@")


def redact(message: str, secrets: list[str]) -> str:
    """Remove credentials from a log message."""
    redacted = _BEARER.sub("Bearer ***", message)
    redacted = _DATABASE_PASSWORD.sub(r"\1***@", redacted)
    for secret in sorted(secrets, key=len, reverse=True):
        if len(secret) >= 4:
            redacted = redacted.replace(secret, "***")
    return redacted


class RedactionFilter(logging.Filter):
    """Rewrite a log record before any handler formats it."""

    def __init__(self, secrets: list[str]) -> None:
        super().__init__()
        self._secrets = secrets

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage(), self._secrets)
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log record."""

    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, str] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "service": self._service,
        }
        run_id = getattr(record, "run_id", None)
        if isinstance(run_id, str):
            payload["run_id"] = run_id
        return json.dumps(payload, ensure_ascii=False)


class StdoutHandler(logging.StreamHandler[TextIO]):
    """Write to the current stdout, including pytest's capture stream."""

    def __init__(self) -> None:
        super().__init__(stream=sys.stdout)

    def emit(self, record: logging.LogRecord) -> None:
        self.stream = sys.stdout
        super().emit(record)


def configure_logging(settings: Settings) -> None:
    """Send redacted JSON logs for the buyerscout logger to stdout."""
    logger = logging.getLogger("buyerscout")
    logger.handlers.clear()
    logger.filters.clear()
    logger.setLevel(settings.log_level)
    logger.propagate = False
    handler = StdoutHandler()
    handler.addFilter(RedactionFilter(settings.secret_values()))
    handler.setFormatter(JsonFormatter(settings.service_name))
    logger.addHandler(handler)
