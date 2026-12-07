"""Add research API columns that the initial create_all may already include.

Revision ID: 0002_research_api
Revises: 0001_initial
Create Date: 2026-12-06

The initial revision creates tables from the current model metadata. A
database that already ran that revision before these columns existed needs
this upgrade. A fresh upgrade finds the columns and leaves them in place.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0002_research_api"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add idempotency and progress columns when a previous database lacks them."""
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("research_runs")}
    if "idempotency_key" not in columns:
        op.add_column("research_runs", sa.Column("idempotency_key", sa.String(length=200)))
    if "request_hash" not in columns:
        op.add_column("research_runs", sa.Column("request_hash", sa.String(length=64)))
    if "progress_stage" not in columns:
        op.add_column("research_runs", sa.Column("progress_stage", sa.String(length=40)))
    names = {item["name"] for item in inspect(bind).get_unique_constraints("research_runs")}
    if "uq_research_runs_idempotency_key" not in names:
        op.create_unique_constraint(
            "uq_research_runs_idempotency_key",
            "research_runs",
            ["idempotency_key"],
        )


def downgrade() -> None:
    """Remove the research API columns."""
    bind = op.get_bind()
    names = {item["name"] for item in inspect(bind).get_unique_constraints("research_runs")}
    if "uq_research_runs_idempotency_key" in names:
        op.drop_constraint("uq_research_runs_idempotency_key", "research_runs", type_="unique")
    columns = {column["name"] for column in inspect(bind).get_columns("research_runs")}
    for name in ("progress_stage", "request_hash", "idempotency_key"):
        if name in columns:
            op.drop_column("research_runs", name)
