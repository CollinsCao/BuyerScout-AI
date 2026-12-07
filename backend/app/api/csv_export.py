"""CSV rendering for a finished research run. Nothing is written to disk."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from io import StringIO

COLUMNS = (
    "company_name",
    "primary_domain",
    "qualification",
    "score",
    "roles",
    "us_presence",
    "geography",
    "product_relevance",
    "buyer_role_score",
    "geographic_score",
    "commercial_fit_score",
    "signal_score",
    "evidence_score",
    "top_signal",
    "evidence_urls",
    "run_id",
    "provider_mode",
)
_TEXT = frozenset(
    {
        "company_name",
        "primary_domain",
        "qualification",
        "roles",
        "us_presence",
        "geography",
        "top_signal",
        "evidence_urls",
        "run_id",
        "provider_mode",
    }
)
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class CsvCompany:
    """One exported company. Numeric fields are already plain numbers."""

    company_name: str
    primary_domain: str
    qualification: str
    score: str
    roles: str
    us_presence: str
    geography: str
    product_relevance: str
    buyer_role_score: str
    geographic_score: str
    commercial_fit_score: str
    signal_score: str
    evidence_score: str
    top_signal: str
    evidence_urls: str
    run_id: str
    provider_mode: str


def protect_text(value: str) -> str:
    """Prefix a spreadsheet formula without changing a numeric token."""
    if value.startswith(_FORMULA):
        return "'" + value
    return value


def render_csv(rows: list[CsvCompany]) -> str:
    """Render UTF-8 CSV text. The caller sets the response charset."""
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        payload = row.__dict__
        writer.writerow(
            {
                column: protect_text(payload[column]) if column in _TEXT else payload[column]
                for column in COLUMNS
            }
        )
    return buffer.getvalue()
