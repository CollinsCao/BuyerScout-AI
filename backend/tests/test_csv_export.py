"""CSV escaping stays independent of PostgreSQL."""

from __future__ import annotations

import csv
from io import StringIO

from app.api.csv_export import COLUMNS, CsvCompany, protect_text, render_csv


def _row(**updates: str) -> CsvCompany:
    base = {column: "" for column in COLUMNS}
    base.update(
        {
            "company_name": "Harbor",
            "primary_domain": "importer.example",
            "qualification": "qualified",
            "score": "80.0",
            "product_relevance": "10",
            "buyer_role_score": "20",
            "geographic_score": "15",
            "signal_score": "15",
            "evidence_score": "8",
            "run_id": "run-1",
            "provider_mode": "fake",
        }
    )
    base.update(updates)
    return CsvCompany(**base)


def test_csv_quotes_commas_and_preserves_unicode_and_newlines() -> None:
    rendered = render_csv(
        [
            _row(
                company_name='Hábitat, "north"\nline',
                top_signal="señal",
                evidence_urls="https://importer.example/a | https://importer.example/b",
            )
        ]
    )
    rows = list(csv.DictReader(StringIO(rendered)))

    assert rendered.startswith(",".join(COLUMNS) + "\n")
    assert rows[0]["company_name"] == 'Hábitat, "north"\nline'
    assert rows[0]["top_signal"] == "señal"
    assert rows[0]["commercial_fit_score"] == ""
    assert rows[0]["provider_mode"] == "fake"


def test_csv_formula_prefix_does_not_change_numeric_scores() -> None:
    rendered = render_csv(
        [
            _row(
                company_name="=1+1",
                primary_domain="+evil.example",
                roles="@importer",
                top_signal="\tcmd",
                geography="\r=cmd",
                score="-10",
                product_relevance="25",
            )
        ]
    )
    rows = list(csv.DictReader(StringIO(rendered)))

    assert rows[0]["company_name"] == "'=1+1"
    assert rows[0]["primary_domain"] == "'+evil.example"
    assert rows[0]["roles"] == "'@importer"
    assert rows[0]["top_signal"] == "'\tcmd"
    assert rows[0]["geography"] == "'\r=cmd"
    assert rows[0]["score"] == "-10"
    assert rows[0]["product_relevance"] == "25"
    assert protect_text("=sum") == "'=sum"
    assert protect_text("80.0") == "80.0"
