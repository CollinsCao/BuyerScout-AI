"""Isolated PostgreSQL fixtures. They skip when no test database is configured."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text
from tests.db_guard import database_name, require_isolated_database

from app.persistence.store import build_engine, build_session_factory, normalize_database_url

_MIGRATION_DATABASE = "buyerscout_migration_test"
_BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def database_url() -> str:
    """Return the isolated repository-test URL, or skip the integration suite."""
    configured = os.environ.get("BUYERSCOUT_TEST_DATABASE_URL")
    if configured is None or configured.strip() == "":
        pytest.skip("BUYERSCOUT_TEST_DATABASE_URL is not set")
    normalized = normalize_database_url(configured)
    require_isolated_database(normalized)
    if database_name(normalized) != "buyerscout_test":
        message = "repository tests require the buyerscout_test database"
        pytest.fail(message)
    return normalized


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    """Upgrade the isolated test database once for this session."""
    _alembic(database_url, "upgrade")
    created = build_engine(database_url)
    yield created
    created.dispose()


@pytest.fixture
def store_factory(engine: Engine) -> Iterator[object]:
    """Give each test an empty database and a session factory."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE "
                "fetch_attempts, discovery_records, "
                "role_evidence, claim_evidence, buying_signals, company_roles, "
                "public_contacts, claims, evidence, run_companies, search_results, "
                "search_queries, checkpoints, ideal_customer_profiles, product_profiles, "
                "companies, research_runs"
            )
        )
    yield build_session_factory(engine)


def migration_database_url(repository_url: str) -> str:
    """Point at the separate database used only for upgrade and downgrade."""
    parts = urlsplit(repository_url)
    return urlunsplit(parts._replace(path=f"/{_MIGRATION_DATABASE}"))


def recreate_migration_database(repository_url: str) -> None:
    """Create buyerscout_migration_test. No other database name is dropped."""
    admin = _psycopg_url(repository_url)
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            (_MIGRATION_DATABASE,),
        )
        connection.execute(f"DROP DATABASE IF EXISTS {_MIGRATION_DATABASE}")
        connection.execute(f"CREATE DATABASE {_MIGRATION_DATABASE}")


def drop_migration_database(repository_url: str) -> None:
    """Drop only the migration database created for this test."""
    admin = _psycopg_url(repository_url)
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            (_MIGRATION_DATABASE,),
        )
        connection.execute(f"DROP DATABASE IF EXISTS {_MIGRATION_DATABASE}")


def _alembic(url: str, action: str) -> None:
    require_isolated_database(url)
    previous = os.environ.get("BUYERSCOUT_DATABASE_URL")
    os.environ["BUYERSCOUT_DATABASE_URL"] = url
    try:
        config = Config(str(_BACKEND / "alembic.ini"))
        if action == "upgrade":
            command.upgrade(config, "head")
        elif action == "downgrade":
            command.downgrade(config, "base")
        else:
            message = "unknown alembic action"
            raise RuntimeError(message)
    finally:
        if previous is None:
            os.environ.pop("BUYERSCOUT_DATABASE_URL", None)
        else:
            os.environ["BUYERSCOUT_DATABASE_URL"] = previous


def _psycopg_url(url: str) -> str:
    normalized = normalize_database_url(url)
    return normalized.replace("postgresql+psycopg://", "postgresql://", 1)
