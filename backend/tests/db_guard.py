"""Refuse persistence tests against anything except the isolated test databases."""

from __future__ import annotations

from urllib.parse import urlsplit

from app.persistence.errors import PersistenceError

ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
ALLOWED_DATABASES = frozenset({"buyerscout_test", "buyerscout_migration_test"})


def database_name(url: str) -> str:
    """Return the database path without a leading slash."""
    return urlsplit(url).path.removeprefix("/")


def require_isolated_database(url: str) -> str:
    """Accept only a loopback URL whose database name is an isolated test name."""
    parts = urlsplit(url)
    name = parts.path.removeprefix("/")
    host = parts.hostname or ""
    if host not in ALLOWED_HOSTS or name not in ALLOWED_DATABASES:
        message = "refusing a database that is not an isolated local test database"
        raise PersistenceError(message)
    return url
