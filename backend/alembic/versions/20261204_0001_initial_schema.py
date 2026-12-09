"""Create the architecture persistence tables.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-04

This baseline creates the tables declared in app.persistence.models. Later
schema changes need a new revision. The expected table set below fails the
migration if that module drifts without a matching update to this revision.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy import inspect

from app.persistence.models import Base

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXPECTED_TABLES = (
    "buying_signals",
    "checkpoints",
    "claim_evidence",
    "claims",
    "companies",
    "company_roles",
    "discovery_records",
    "fetch_attempts",
    "evidence",
    "ideal_customer_profiles",
    "product_profiles",
    "public_contacts",
    "research_runs",
    "role_evidence",
    "run_companies",
    "search_queries",
    "search_results",
)


def upgrade() -> None:
    """Create every persistence table."""
    bind = op.get_bind()
    Base.metadata.create_all(bind)
    present = set(inspect(bind).get_table_names())
    missing = [name for name in EXPECTED_TABLES if name not in present]
    if missing:
        message = "initial migration did not create " + ", ".join(missing)
        raise RuntimeError(message)


def downgrade() -> None:
    """Drop every persistence table. The Alembic version table stays."""
    Base.metadata.drop_all(op.get_bind())
