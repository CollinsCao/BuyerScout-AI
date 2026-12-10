"""Typed application settings."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit

from pydantic import Field, SecretStr, field_serializer, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_VERSION = "0.1.0"
SERVICE_NAME = "buyerscout-api"


class Settings(BaseSettings):
    """Environment-backed configuration for the API process."""

    model_config = SettingsConfigDict(
        env_prefix="BUYERSCOUT_",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    environment: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"
    database_url: SecretStr | None = None
    bind_host: str = Field(default="127.0.0.1", min_length=1)
    bind_port: int = Field(default=8000, ge=1, le=65535)
    web_origin: str = "http://127.0.0.1:3000"
    live_mode: bool = False
    demo_mode: bool = False
    industry_pack_dir: str | None = None
    max_concurrent_runs: int = Field(default=2, ge=1, le=4)
    tavily_api_key: SecretStr | None = None
    firecrawl_api_key: SecretStr | None = None
    sam_gov_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = ""
    firecrawl_enabled: bool = False
    sam_gov_enabled: bool = False

    @property
    def service_name(self) -> str:
        """Stable service name included in health and logs."""
        return SERVICE_NAME

    @property
    def version(self) -> str:
        """Explicit application version."""
        return APP_VERSION

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        normalized = value.upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if normalized not in allowed:
            message = "BUYERSCOUT_LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL"
            raise ValueError(message)
        return normalized

    @field_validator("industry_pack_dir", mode="before")
    @classmethod
    def blank_pack_dir_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator(
        "database_url",
        "tavily_api_key",
        "firecrawl_api_key",
        "sam_gov_api_key",
        "anthropic_api_key",
        mode="before",
    )
    @classmethod
    def blank_secret_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("anthropic_model", mode="before")
    @classmethod
    def strip_model_id(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("database_url")
    @classmethod
    def database_url_must_be_postgresql(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        url = value.get_secret_value()
        if url.startswith(("postgresql://", "postgresql+psycopg://")):
            return value
        message = "BUYERSCOUT_DATABASE_URL must start with postgresql:// or postgresql+psycopg://"
        raise ValueError(message)

    @field_serializer(
        "database_url",
        "tavily_api_key",
        "firecrawl_api_key",
        "sam_gov_api_key",
        "anthropic_api_key",
        when_used="always",
    )
    def hide_secret(self, value: SecretStr | None) -> str | None:
        if value is None:
            return None
        return "**********"

    def secret_values(self) -> list[str]:
        """Return secret strings that logs must redact."""
        secrets: list[str] = []
        if self.database_url is not None:
            raw_url = self.database_url.get_secret_value()
            secrets.append(raw_url)
            password = urlsplit(raw_url).password
            if password:
                secrets.append(unquote(password))
        for key in (
            self.tavily_api_key,
            self.firecrawl_api_key,
            self.sam_gov_api_key,
            self.anthropic_api_key,
        ):
            if key is not None:
                secrets.append(key.get_secret_value())
        return secrets


def load_settings() -> Settings:
    """Load settings from the environment, and from a local .env when enabled."""
    if os.getenv("BUYERSCOUT_DISABLE_ENV_FILE") == "1":
        return Settings()
    for candidate in (Path.cwd() / ".env", Path(__file__).resolve().parents[3] / ".env"):
        if candidate.is_file():
            return _settings_from_file(candidate)
    return Settings()


def _settings_from_file(env_file: Path) -> Settings:
    class FileSettings(Settings):
        model_config = SettingsConfigDict(
            env_prefix="BUYERSCOUT_",
            extra="ignore",
            case_sensitive=False,
            hide_input_in_errors=True,
            env_file=env_file,
        )

    return FileSettings()
