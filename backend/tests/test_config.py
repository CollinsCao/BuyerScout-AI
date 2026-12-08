"""Typed settings defaults, overrides, and validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import APP_VERSION, SERVICE_NAME, Settings


def test_defaults_disable_live_mode_and_bind_localhost() -> None:
    settings = Settings()

    assert settings.environment == "local"
    assert settings.log_level == "INFO"
    assert settings.database_url is None
    assert settings.bind_host == "127.0.0.1"
    assert settings.bind_port == 8000
    assert settings.web_origin == "http://127.0.0.1:3000"
    assert settings.live_mode is False
    assert settings.demo_mode is False
    assert settings.service_name == SERVICE_NAME
    assert settings.version == APP_VERSION


def test_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUYERSCOUT_ENVIRONMENT", "production")
    monkeypatch.setenv("BUYERSCOUT_LOG_LEVEL", "debug")
    monkeypatch.setenv("BUYERSCOUT_BIND_HOST", "127.0.0.1")
    monkeypatch.setenv("BUYERSCOUT_BIND_PORT", "9001")
    monkeypatch.setenv("BUYERSCOUT_LIVE_MODE", "false")
    monkeypatch.setenv(
        "BUYERSCOUT_DATABASE_URL",
        "postgresql://buyerscout:override-secret@127.0.0.1:5432/buyerscout",
    )

    settings = Settings()

    assert settings.environment == "production"
    assert settings.log_level == "DEBUG"
    assert settings.bind_host == "127.0.0.1"
    assert settings.bind_port == 9001
    assert settings.live_mode is False
    assert settings.database_url is not None
    assert settings.database_url.get_secret_value().endswith("/buyerscout")


def test_live_mode_can_be_enabled_explicitly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUYERSCOUT_LIVE_MODE", "true")

    assert Settings().live_mode is True


def test_demo_mode_stays_off_unless_it_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().demo_mode is False

    monkeypatch.setenv("BUYERSCOUT_DEMO_MODE", "true")

    assert Settings().demo_mode is True
    assert Settings().live_mode is False


@pytest.mark.parametrize(
    "environment",
    [
        {"BUYERSCOUT_ENVIRONMENT": "staging"},
        {"BUYERSCOUT_LOG_LEVEL": "verbose"},
        {"BUYERSCOUT_BIND_PORT": "0"},
        {"BUYERSCOUT_BIND_PORT": "70000"},
        {"BUYERSCOUT_BIND_HOST": ""},
        {"BUYERSCOUT_DATABASE_URL": "mysql://buyerscout:secret@127.0.0.1/buyerscout"},
        {"BUYERSCOUT_LIVE_MODE": "sometimes"},
        {"BUYERSCOUT_DEMO_MODE": "sometimes"},
    ],
)
def test_invalid_configuration_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
    environment: dict[str, str],
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError) as captured:
        Settings()
    rendered = str(captured.value)
    for value in environment.values():
        if len(value) >= 4:
            assert value not in rendered


def test_settings_representation_hides_the_database_password() -> None:
    settings = Settings(
        database_url="postgresql://buyerscout:representation-secret@127.0.0.1/buyerscout",
    )

    rendered = repr(settings)
    dumped = str(settings.model_dump())
    assert "representation-secret" not in rendered
    assert "representation-secret" not in dumped
