"""Add discovery records, fetch diagnostics, and query intent.

Revision ID: 0004_discovery_reliability
Revises: 0003_provider_mode
Create Date: 2026-12-09

A fresh database already has these objects because revision 0001 creates the
current models. An older database, including the first live run, receives
additive columns and tables. Existing company rows stay confirmed and
unqualified. Evidence text is not rewritten.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision: str = "0004_discovery_reliability"
down_revision: str | None = "0003_provider_mode"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SOURCE_CLASS = (
    "source_class IN ('potential_buyer_website', 'discovery_source', 'contextual_source', "
    "'irrelevant_source', 'unknown_source')"
)
_IDENTITY = "identity_status IN ('provisional', 'confirmed')"
_OUTCOME = "outcome IN ('unresolved', 'rejected', 'resolved')"


def upgrade() -> None:
    """Add reliability columns and tables when a previous database lacks them."""
    bind = op.get_bind()
    _add_column(
        "search_queries",
        sa.Column("intent", sa.String(length=80), nullable=False, server_default="role_search"),
    )
    _add_column(
        "search_queries",
        sa.Column("rationale", sa.Text(), nullable=False, server_default=""),
    )
    _add_column(
        "search_results",
        sa.Column(
            "source_class",
            sa.String(length=40),
            nullable=False,
            server_default="unknown_source",
        ),
    )
    _add_column(
        "run_companies",
        sa.Column(
            "identity_status",
            sa.String(length=32),
            nullable=False,
            server_default="confirmed",
        ),
    )
    _check("search_results", "ck_search_results_source_class", _SOURCE_CLASS)
    _check("run_companies", "ck_run_companies_identity_status", _IDENTITY)
    tables = set(inspect(bind).get_table_names())
    if "discovery_records" not in tables:
        op.create_table(
            "discovery_records",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "run_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("research_runs.id"),
                nullable=False,
            ),
            sa.Column("source_url", sa.Text(), nullable=False),
            sa.Column("publisher_domain", sa.String(length=253), nullable=False),
            sa.Column("source_class", sa.String(length=40), nullable=False),
            sa.Column("title", sa.Text(), nullable=False),
            sa.Column("lead_name", sa.Text(), nullable=True),
            sa.Column("outcome", sa.String(length=32), nullable=False),
            sa.Column("note", sa.Text(), nullable=False),
        )
        op.create_index("ix_discovery_records_run_id", "discovery_records", ["run_id"])
    if "fetch_attempts" not in tables:
        op.create_table(
            "fetch_attempts",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "run_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("research_runs.id"),
                nullable=False,
            ),
            sa.Column(
                "company_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("companies.id"),
                nullable=True,
            ),
            sa.Column("url", sa.Text(), nullable=False),
            sa.Column("error_category", sa.String(length=80), nullable=False),
            sa.Column("http_status", sa.Integer(), nullable=True),
            sa.Column("robots_outcome", sa.String(length=32), nullable=False),
            sa.Column("redirect_outcome", sa.String(length=32), nullable=False),
            sa.Column("attempt_count", sa.Integer(), nullable=False),
            sa.Column("elapsed_ms", sa.Integer(), nullable=False),
            sa.Column("retryable", sa.Boolean(), nullable=False),
        )
        op.create_index("ix_fetch_attempts_run_id", "fetch_attempts", ["run_id"])
    _check("discovery_records", "ck_discovery_records_source_class", _SOURCE_CLASS)
    _check("discovery_records", "ck_discovery_records_outcome", _OUTCOME)


def downgrade() -> None:
    """Remove the reliability tables and columns."""
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "fetch_attempts" in tables:
        op.drop_table("fetch_attempts")
    if "discovery_records" in tables:
        op.drop_table("discovery_records")
    _drop_check("run_companies", "ck_run_companies_identity_status")
    _drop_check("search_results", "ck_search_results_source_class")
    _drop_column("run_companies", "identity_status")
    _drop_column("search_results", "source_class")
    _drop_column("search_queries", "rationale")
    _drop_column("search_queries", "intent")


def _add_column(table: str, column: sa.Column[object]) -> None:
    bind = op.get_bind()
    names = {item["name"] for item in inspect(bind).get_columns(table)}
    if column.name not in names:
        op.add_column(table, column)


def _drop_column(table: str, name: str) -> None:
    bind = op.get_bind()
    names = {item["name"] for item in inspect(bind).get_columns(table)}
    if name in names:
        op.drop_column(table, name)


def _check(table: str, name: str, expression: str) -> None:
    bind = op.get_bind()
    if table not in set(inspect(bind).get_table_names()):
        return
    names = {item["name"] for item in inspect(bind).get_check_constraints(table)}
    if name not in names:
        op.create_check_constraint(name, table, expression)


def _drop_check(table: str, name: str) -> None:
    bind = op.get_bind()
    names = {item["name"] for item in inspect(bind).get_check_constraints(table)}
    if name in names:
        op.drop_constraint(name, table, type_="check")
