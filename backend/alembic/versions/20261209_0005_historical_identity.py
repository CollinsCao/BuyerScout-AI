"""Mark unsupported historical identities as legacy_unknown.

Revision ID: 0005_historical_identity
Revises: 0004_discovery_reliability
Create Date: 2026-12-09

Revision 0004 added identity_status with a default of confirmed. That default
labeled every older company as confirmed, including rows whose names came from
search titles and whose pages were never retrieved. This revision does not
rewrite scores, evidence, qualification, canonical names, or run outcomes.
A confirmed row stays confirmed only when a stored page excerpt contains the
canonical name. Every other confirmed row becomes legacy_unknown.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

from app.persistence.identity import page_supports_canonical_name

revision: str = "0005_historical_identity"
down_revision: str | None = "0004_discovery_reliability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECK = "ck_run_companies_identity_status"
_LEGACY = "identity_status IN ('provisional', 'confirmed', 'legacy_unknown')"
_PREVIOUS = "identity_status IN ('provisional', 'confirmed')"


def upgrade() -> None:
    """Allow legacy_unknown and reclassify confirmed rows that lack page support."""
    _replace_check(_LEGACY)
    op.alter_column(
        "run_companies",
        "identity_status",
        server_default=sa.text("'provisional'"),
    )
    _reclassify()


def downgrade() -> None:
    """Collapse the historical distinction back to the previous confirmed label.

    Scores, evidence, qualification, names, and run outcomes stay as they are.
    The previous check constraint cannot store legacy_unknown.
    """
    op.execute(
        text(
            "UPDATE run_companies SET identity_status = 'confirmed' "
            "WHERE identity_status = 'legacy_unknown'"
        )
    )
    _replace_check(_PREVIOUS)
    op.alter_column(
        "run_companies",
        "identity_status",
        server_default=sa.text("'confirmed'"),
    )


def _reclassify() -> None:
    bind = op.get_bind()
    rows = bind.execute(
        text(
            """
            SELECT rc.run_id, rc.company_id, c.canonical_name
            FROM run_companies AS rc
            JOIN companies AS c ON c.id = rc.company_id
            WHERE rc.identity_status = 'confirmed'
            """
        )
    ).all()
    for run_id, company_id, canonical_name in rows:
        excerpts = bind.execute(
            text(
                """
                SELECT excerpt
                FROM evidence
                WHERE run_id = :run_id
                  AND company_id = :company_id
                  AND source_type = 'page_extract'
                """
            ),
            {"run_id": run_id, "company_id": company_id},
        ).scalars()
        if page_supports_canonical_name(str(canonical_name or ""), list(excerpts)):
            continue
        bind.execute(
            text(
                """
                UPDATE run_companies
                SET identity_status = 'legacy_unknown'
                WHERE run_id = :run_id
                  AND company_id = :company_id
                  AND identity_status = 'confirmed'
                """
            ),
            {"run_id": run_id, "company_id": company_id},
        )


def _replace_check(expression: str) -> None:
    bind = op.get_bind()
    if "run_companies" not in set(inspect(bind).get_table_names()):
        return
    current = {
        item["name"]: str(item.get("sqltext", ""))
        for item in inspect(bind).get_check_constraints("run_companies")
    }
    existing = current.get(_CHECK, "")
    if "legacy_unknown" in existing and "legacy_unknown" in expression:
        return
    if "legacy_unknown" not in existing and "legacy_unknown" not in expression and existing:
        return
    if _CHECK in current:
        op.drop_constraint(_CHECK, "run_companies", type_="check")
    op.create_check_constraint(_CHECK, "run_companies", expression)
