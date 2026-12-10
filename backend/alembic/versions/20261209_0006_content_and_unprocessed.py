"""Record content quality and unprocessed candidates.

Revision ID: 0006_content_and_unprocessed
Revises: 0005_historical_identity
Create Date: 2026-12-09

A fresh database already has these columns because revision 0001 creates the
current models. An older database receives them here. Existing scored rows
keep their scores, qualification, evidence text, and run status. The new
processing status defaults to scored. Evidence content quality defaults to
unassessed. This revision does not recompute a historical score.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0006_content_and_unprocessed"
down_revision: str | None = "0005_historical_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_QUALIFICATION = "qualification IN ('qualified', 'unqualified', 'rejected', 'unprocessed')"
_OLD_QUALIFICATION = "qualification IN ('qualified', 'unqualified', 'rejected')"
_PROCESSING = "processing_status IN ('scored', 'unprocessed')"
_SCORE = (
    "(processing_status = 'scored' AND qualification IN ('qualified', 'unqualified', 'rejected') "
    "AND score_earned IS NOT NULL AND score_applicable IS NOT NULL "
    "AND score_earned >= 0 AND score_applicable >= 0 AND score_earned <= score_applicable) "
    "OR (processing_status = 'unprocessed' AND qualification = 'unprocessed' "
    "AND score_earned IS NULL AND score_applicable IS NULL)"
)
_OLD_SCORE = "score_earned >= 0 AND score_applicable >= 0 AND score_earned <= score_applicable"
_CONTENT = (
    "content_quality IS NULL OR content_quality IN "
    "('substantive', 'boilerplate', 'insufficient', 'unassessed')"
)
_EVIDENCE_CONTENT = (
    "content_quality IN ('substantive', 'boilerplate', 'insufficient', 'unassessed')"
)


def upgrade() -> None:
    """Add content and processing columns without rewriting stored scores."""
    _add_column(
        "run_companies",
        sa.Column(
            "processing_status",
            sa.String(length=32),
            nullable=False,
            server_default="scored",
        ),
    )
    _add_column("run_companies", sa.Column("content_quality", sa.String(length=32), nullable=True))
    _add_column(
        "run_companies",
        sa.Column("extraction_outcome", sa.String(length=80), nullable=True),
    )
    _add_column(
        "evidence",
        sa.Column(
            "content_quality",
            sa.String(length=32),
            nullable=False,
            server_default="unassessed",
        ),
    )
    op.alter_column("run_companies", "score_earned", existing_type=sa.Integer(), nullable=True)
    op.alter_column("run_companies", "score_applicable", existing_type=sa.Integer(), nullable=True)
    _replace_check("run_companies", "ck_run_companies_qualification", _QUALIFICATION)
    _replace_check("run_companies", "ck_run_companies_score", _SCORE)
    _check("run_companies", "ck_run_companies_processing_status", _PROCESSING)
    _check("run_companies", "ck_run_companies_content_quality", _CONTENT)
    _check("evidence", "ck_evidence_content_quality", _EVIDENCE_CONTENT)


def downgrade() -> None:
    """Remove the new columns. Scored rows and their evidence text stay."""
    if _table_exists("run_companies"):
        op.execute("DELETE FROM run_companies WHERE qualification = 'unprocessed'")
    _drop_check("run_companies", "ck_run_companies_score")
    _drop_check("run_companies", "ck_run_companies_qualification")
    _drop_check("run_companies", "ck_run_companies_processing_status")
    _drop_check("run_companies", "ck_run_companies_content_quality")
    _drop_check("evidence", "ck_evidence_content_quality")
    if _column_exists("run_companies", "score_earned"):
        op.alter_column("run_companies", "score_earned", existing_type=sa.Integer(), nullable=False)
    if _column_exists("run_companies", "score_applicable"):
        op.alter_column(
            "run_companies",
            "score_applicable",
            existing_type=sa.Integer(),
            nullable=False,
        )
    _check("run_companies", "ck_run_companies_qualification", _OLD_QUALIFICATION)
    _check("run_companies", "ck_run_companies_score", _OLD_SCORE)
    _drop_column("run_companies", "processing_status")
    _drop_column("run_companies", "content_quality")
    _drop_column("run_companies", "extraction_outcome")
    _drop_column("evidence", "content_quality")


def _add_column(table: str, column: sa.Column[object]) -> None:
    if not _column_exists(table, column.name):
        op.add_column(table, column)


def _drop_column(table: str, name: str) -> None:
    if _column_exists(table, name):
        op.drop_column(table, name)


def _column_exists(table: str, name: str) -> bool:
    bind = op.get_bind()
    if not _table_exists(table):
        return False
    return name in {column["name"] for column in inspect(bind).get_columns(table)}


def _table_exists(table: str) -> bool:
    return table in set(inspect(op.get_bind()).get_table_names())


def _check(table: str, name: str, expression: str) -> None:
    if not _table_exists(table):
        return
    names = {item["name"] for item in inspect(op.get_bind()).get_check_constraints(table)}
    if name not in names:
        op.create_check_constraint(name, table, expression)


def _replace_check(table: str, name: str, expression: str) -> None:
    _drop_check(table, name)
    _check(table, name, expression)


def _drop_check(table: str, name: str) -> None:
    if not _table_exists(table):
        return
    names = {item["name"] for item in inspect(op.get_bind()).get_check_constraints(table)}
    if name in names:
        op.drop_constraint(name, table, type_="check")
