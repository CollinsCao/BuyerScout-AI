"""Store the provider mode that produced each research run.

Revision ID: 0003_provider_mode
Revises: 0002_research_api
Create Date: 2026-12-08

A fresh database already has this column because revision 0001 creates tables
from the current model. An older database receives the column here. Existing
rows default to fake: before this revision the API did not persist a distinct
demo or live mode.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0003_provider_mode"
down_revision: str | None = "0002_research_api"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECK = "provider_mode IN ('fake', 'demo', 'live')"


def upgrade() -> None:
    """Add provider_mode when a previous database lacks it."""
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("research_runs")}
    if "provider_mode" not in columns:
        op.add_column(
            "research_runs",
            sa.Column("provider_mode", sa.String(length=16), nullable=False, server_default="fake"),
        )
    names = {item["name"] for item in inspect(bind).get_check_constraints("research_runs")}
    if "ck_research_runs_provider_mode" not in names:
        op.create_check_constraint(
            "ck_research_runs_provider_mode",
            "research_runs",
            _CHECK,
        )


def downgrade() -> None:
    """Remove the stored provider mode."""
    bind = op.get_bind()
    names = {item["name"] for item in inspect(bind).get_check_constraints("research_runs")}
    if "ck_research_runs_provider_mode" in names:
        op.drop_constraint(
            "ck_research_runs_provider_mode",
            "research_runs",
            type_="check",
        )
    columns = {column["name"] for column in inspect(bind).get_columns("research_runs")}
    if "provider_mode" in columns:
        op.drop_column("research_runs", "provider_mode")
