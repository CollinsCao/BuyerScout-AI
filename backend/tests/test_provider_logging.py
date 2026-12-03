"""Provider logs keep the JSON shape and omit secrets, bodies, and full URLs."""

from __future__ import annotations

import inspect
import json
import logging

import pytest

from app.core.config import Settings
from app.core.logging import configure_logging, log_provider_operation


def test_provider_operation_log_has_safe_fields_only(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(
        Settings(
            database_url="postgresql://buyerscout:sample-secret-value@127.0.0.1:5432/buyerscout",
        )
    )
    log_provider_operation(
        logging.getLogger("buyerscout.providers"),
        provider="fake_fetch",
        operation="fetch",
        outcome="ok",
        attempt=1,
        budget_consumed=1,
        duration_ms=4,
        run_id="run-9",
        host="buyer.example",
        http_status=200,
        byte_length=20,
        content_hash="abc123",
    )
    payload = json.loads(capsys.readouterr().out.strip())

    assert payload["message"] == "provider operation"
    assert payload["provider"] == "fake_fetch"
    assert payload["operation"] == "fetch"
    assert payload["outcome"] == "ok"
    assert payload["attempt"] == 1
    assert payload["budget_consumed"] == 1
    assert payload["duration_ms"] == 4
    assert payload["run_id"] == "run-9"
    assert payload["host"] == "buyer.example"
    assert payload["http_status"] == 200
    assert payload["service"] == "buyerscout-api"
    assert "body" not in payload
    assert "url" not in payload
    assert "authorization" not in payload


def test_logged_secrets_urls_and_bodies_are_redacted(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(
        Settings(
            database_url="postgresql://buyerscout:sample-secret-value@127.0.0.1:5432/buyerscout",
        )
    )
    logger = logging.getLogger("buyerscout.providers")
    logger.info(
        "fetched %s Authorization: Bearer super-token-value body=%s api_key=%s",
        "https://user:secret-token@buyer.example/path?api_key=super-secret-key",
        "UNIQUE-BODY-MARKER",
        "sk-test-secret-value",
    )
    log_provider_operation(
        logger,
        provider="fake_fetch",
        operation="fetch",
        outcome="error",
        attempt=1,
        budget_consumed=1,
        duration_ms=1,
        host="https://user:secret-token@buyer.example/path?api_key=super-secret-key",
    )
    rendered = capsys.readouterr().out

    assert "sample-secret-value" not in rendered
    assert "super-token-value" not in rendered
    assert "secret-token" not in rendered
    assert "super-secret-key" not in rendered
    assert "sk-test-secret-value" not in rendered
    assert "UNIQUE-BODY-MARKER" not in rendered
    assert "buyer.example" in rendered


def test_provider_log_helper_does_not_accept_a_body_or_raw_url() -> None:
    parameters = inspect.signature(log_provider_operation).parameters

    assert "body" not in parameters
    assert "url" not in parameters
    assert "authorization" not in parameters
