"""JSON logs and secret redaction."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import datetime

import pytest

from app.core.config import Settings
from app.core.logging import configure_logging


@pytest.fixture
def log_output(capsys: pytest.CaptureFixture[str]) -> Iterator[logging.Logger]:
    settings = Settings(
        database_url="postgresql://buyerscout:sample-secret-value@127.0.0.1:5432/buyerscout",
    )
    configure_logging(settings)
    yield logging.getLogger("buyerscout.test")
    captured = capsys.readouterr()
    assert "sample-secret-value" not in captured.out
    assert "sample-secret-value" not in captured.err


def test_logs_are_json_on_stdout(
    capsys: pytest.CaptureFixture[str],
    log_output: logging.Logger,
) -> None:
    log_output.info("application started", extra={"run_id": "run-123"})
    line = capsys.readouterr().out.strip().splitlines()[-1]
    payload = json.loads(line)

    assert set(payload) == {"timestamp", "level", "logger", "message", "service", "run_id"}
    assert payload["level"] == "INFO"
    assert payload["logger"] == "buyerscout.test"
    assert payload["message"] == "application started"
    assert payload["service"] == "buyerscout-api"
    assert payload["run_id"] == "run-123"
    datetime.fromisoformat(payload["timestamp"])


def test_logged_database_url_and_bearer_token_are_redacted(
    capsys: pytest.CaptureFixture[str],
    log_output: logging.Logger,
) -> None:
    log_output.info(
        "connecting with %s and Authorization: Bearer super-token-value",
        "postgresql://buyerscout:sample-secret-value@127.0.0.1:5432/buyerscout",
    )
    rendered = capsys.readouterr().out

    assert "sample-secret-value" not in rendered
    assert "super-token-value" not in rendered
    assert "Bearer ***" in rendered
    assert "***@" in rendered


@pytest.mark.asyncio
async def test_lifespan_logs_start_and_stop_without_secrets(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.main import create_app

    settings = Settings(
        database_url="postgresql://buyerscout:lifecycle-secret@127.0.0.1/buyerscout",
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        pass
    rendered = capsys.readouterr().out

    assert "application started" in rendered
    assert "application stopped" in rendered
    assert "lifecycle-secret" not in rendered


def test_environment_secret_is_absent_from_an_ordinary_log_line(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "BUYERSCOUT_DATABASE_URL",
        "postgresql://buyerscout:env-only-secret@127.0.0.1:5432/buyerscout",
    )
    configure_logging(Settings())
    logging.getLogger("buyerscout.test").info("startup complete")
    rendered = capsys.readouterr().out

    assert "env-only-secret" not in rendered
    assert "startup complete" in rendered
