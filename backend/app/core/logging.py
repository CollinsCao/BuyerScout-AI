"""JSON logging with secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import TextIO
from urllib.parse import urlsplit

from app.core.config import Settings

_BEARER = re.compile(r"(?i)\bBearer\s+\S+")
_DATABASE_PASSWORD = re.compile(r"(?i)((?:postgresql|postgres)(?:\+\w+)?://[^:\s/]+:)([^@\s]+)@")
_URL = re.compile(r"https?://[^\s\"']+")
_BODY = re.compile(r"(?i)\bbody=[^\s]+")
_ASSIGNMENT = re.compile(
    r"(?i)\b((?:api[_-]?key|apikey|access_token|token|secret|password)\s*=\s*)(\S+)"
)
_SECRET_KEY = re.compile(r"\b(?:sk-|tvly-|fc-)[A-Za-z0-9_-]+")
_OPTIONAL_STRINGS = (
    "run_id",
    "provider",
    "operation",
    "outcome",
    "host",
    "content_hash",
)
_OPTIONAL_INTS = (
    "duration_ms",
    "attempt",
    "budget_consumed",
    "http_status",
    "byte_length",
)


def redact(message: str, secrets: list[str]) -> str:
    """Remove credentials, raw bodies, and full URLs from a log message."""
    redacted = _BEARER.sub("Bearer ***", message)
    redacted = _DATABASE_PASSWORD.sub(r"\1***@", redacted)
    redacted = _URL.sub(_redact_url, redacted)
    redacted = _BODY.sub("body=***", redacted)
    redacted = _ASSIGNMENT.sub(r"\1***", redacted)
    redacted = _SECRET_KEY.sub("sk-***", redacted)
    for secret in sorted(secrets, key=len, reverse=True):
        if len(secret) >= 4:
            redacted = redacted.replace(secret, "***")
    return redacted


def _redact_url(match: re.Match[str]) -> str:
    parts = urlsplit(match.group(0))
    host = parts.hostname or ""
    return f"{parts.scheme}://{host}/"


class RedactionFilter(logging.Filter):
    """Rewrite a log record before any handler formats it."""

    def __init__(self, secrets: list[str]) -> None:
        super().__init__()
        self._secrets = secrets

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage(), self._secrets)
        record.args = ()
        for name in _OPTIONAL_STRINGS:
            value = getattr(record, name, None)
            if isinstance(value, str):
                setattr(record, name, redact(value, self._secrets))
        return True


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log record."""

    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, str | int] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "service": self._service,
        }
        for name in _OPTIONAL_STRINGS:
            value = getattr(record, name, None)
            if isinstance(value, str):
                payload[name] = value
        for name in _OPTIONAL_INTS:
            number = getattr(record, name, None)
            if isinstance(number, int) and not isinstance(number, bool):
                payload[name] = number
        return json.dumps(payload, ensure_ascii=False)


def log_provider_operation(
    logger: logging.Logger,
    *,
    provider: str,
    operation: str,
    outcome: str,
    attempt: int,
    budget_consumed: int,
    duration_ms: int,
    run_id: str | None = None,
    host: str | None = None,
    http_status: int | None = None,
    byte_length: int | None = None,
    content_hash: str | None = None,
) -> None:
    """Log one provider call without a body, credential, or full URL."""
    extra: dict[str, str | int] = {
        "provider": provider,
        "operation": operation,
        "outcome": outcome,
        "attempt": attempt,
        "budget_consumed": budget_consumed,
        "duration_ms": duration_ms,
    }
    if run_id is not None:
        extra["run_id"] = run_id
    if host is not None:
        extra["host"] = host
    if http_status is not None:
        extra["http_status"] = http_status
    if byte_length is not None:
        extra["byte_length"] = byte_length
    if content_hash is not None:
        extra["content_hash"] = content_hash
    logger.info("provider operation", extra=extra)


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
