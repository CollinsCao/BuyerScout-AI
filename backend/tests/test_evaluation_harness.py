"""Offline fixture evaluation. These tests do not call a live provider."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tests.network_guard import block_network

from app.evaluation import __main__ as evaluation_main
from app.evaluation.load import load_dataset
from app.evaluation.report import build_report, render_markdown
from app.evaluation.runner import run_case, run_dataset
from app.evaluation.schema import DATASET_ID, MARKER
from app.industry.loader import default_industry_pack_dir, load_industry_pack

_REQUIRED = {
    "precision_at_5",
    "precision_at_10",
    "precision_available",
    "recall",
    "buyer_role_exact_set_accuracy",
    "per_role_precision_and_recall",
    "evidence_integrity",
    "claim_support",
    "duplicate_rate",
    "false_merge_count",
    "buying_signal_precision_by_directness",
    "per_run_latency_ms",
    "median_latency_ms",
    "provider_usage",
    "dollar_cost",
    "cost_per_qualified_buyer",
}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    block_network(monkeypatch, "evaluation harness opened a network socket")


def test_dataset_schema_keeps_gold_out_of_discovery() -> None:
    dataset = load_dataset(DATASET_ID)
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")

    assert dataset.dataset_id == "home_appliances_v1"
    assert dataset.version == 1
    assert dataset.industry_pack_hash == pack.content_hash
    assert len({case.case_id for case in dataset.cases}) == len(dataset.cases)
    assert "unretrieved-buyer.example" in dataset.held_out_domains
    discovery = json.dumps(
        [
            {
                "research_input": case.research_input.model_dump(mode="json"),
                "provider_responses": case.provider_responses.model_dump(mode="json"),
            }
            for case in dataset.cases
        ]
    )
    assert MARKER not in discovery
    assert "unretrieved-buyer.example" not in discovery
    coverage = {item for case in dataset.cases for item in case.coverage}
    assert {
        "missing_us_presence",
        "contradicted_evidence",
        "competitors",
        "foreign_headquarters_with_verified_us_operations",
        "duplicates",
        "irrelevant_publishers",
        "unsupported_claims",
        "unprocessed_candidates",
    } <= coverage


@pytest.mark.asyncio
async def test_discovery_queries_do_not_include_the_held_out_buyer() -> None:
    dataset = load_dataset(DATASET_ID)
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    case = next(item for item in dataset.cases if item.case_id == "unretrieved_relevant_buyer")
    result = await run_case(case, pack, datetime(2026, 6, 1, tzinfo=UTC))

    blob = "\n".join(result.searched_text)
    assert "unretrieved-buyer.example" not in blob
    assert MARKER not in blob
    assert result.fetched_urls == ()


@pytest.mark.asyncio
async def test_fixture_report_is_offline_and_does_not_invent_cost() -> None:
    dataset = load_dataset(DATASET_ID)
    runs, gold, pack = await run_dataset(dataset)
    report = build_report(
        runs,
        gold,
        dataset_id=dataset.dataset_id,
        dataset_version=dataset.version,
        industry_pack_id=pack.id,
        pack_hash=pack.content_hash,
        pack_roles=[role.id for role in pack.roles],
        command="uv run python -m app.evaluation --dataset home_appliances_v1",
        live=False,
        code_revision="a" * 40,
    )

    assert report.live is False
    assert report.provider_mode == "fake"
    assert report.benchmark_kind == "offline_fixture"
    assert report.business_effectiveness == "unmeasured"
    assert {row.metric for row in report.rows} >= _REQUIRED
    assert all(row.live is False for row in report.rows)
    assert all(row.reason is None or row.value is None for row in report.rows)
    dollar = next(row for row in report.rows if row.metric == "dollar_cost")
    per_buyer = next(row for row in report.rows if row.metric == "cost_per_qualified_buyer")
    recall = next(row for row in report.rows if row.metric == "recall")
    assert dollar.value is None and dollar.reason == "price_table_absent"
    assert per_buyer.value is None and per_buyer.reason == "price_table_absent"
    assert recall.reason is None and recall.value == 16 / 17
    assert recall.numerator == 16 and recall.denominator == 17
    qualified_recall = next(row for row in report.rows if row.metric == "qualified_buyer_recall")
    assert qualified_recall.value == 13 / 17
    assert qualified_recall.numerator == 13 and qualified_recall.denominator == 17
    pooled_five = next(
        row for row in report.rows if row.metric == "precision_at_5" and row.aggregation == "pooled"
    )
    pooled_available = next(
        row
        for row in report.rows
        if row.metric == "precision_available" and row.aggregation == "pooled"
    )
    short_case = next(
        row
        for row in report.rows
        if row.metric == "precision_at_5" and row.case_id == "unsupported_claim"
    )
    full_case = next(
        row
        for row in report.rows
        if row.metric == "precision_at_10" and row.case_id == "qualifying_buyers"
    )
    duplicate_rate = next(row for row in report.rows if row.metric == "duplicate_rate")
    logical = next(row for row in report.rows if row.metric == "median_latency_ms")
    diagnostic = [
        row for row in report.rows if row.metric == "fixture_execution_ms" and row.case_id
    ]
    macro_available = next(
        row
        for row in report.rows
        if row.metric == "precision_available" and row.aggregation == "macro"
    )
    role_accuracy = next(
        row for row in report.rows if row.metric == "buyer_role_exact_set_accuracy"
    )
    integrity = next(row for row in report.rows if row.metric == "evidence_integrity")
    support = next(row for row in report.rows if row.metric == "claim_support")
    assert pooled_five.numerator == 5 and pooled_five.denominator == 5
    assert pooled_available.numerator == 13 and pooled_available.denominator == 14
    assert macro_available.denominator == 4 and macro_available.value == 0.75
    assert role_accuracy.numerator == 16 and role_accuracy.denominator == 21
    assert integrity.numerator == 33 and integrity.denominator == 33
    assert support.numerator == 31 and support.denominator == 33
    assert short_case.value is None and short_case.reason == "insufficient_k"
    assert full_case.value == 1
    assert duplicate_rate.numerator == 1 and duplicate_rate.denominator == 1
    assert logical.value == 0
    assert diagnostic
    assert all(isinstance(row.value, float) and row.value > 0 for row in diagnostic)
    deferred = next(
        company
        for run in runs
        if run.case_id == "unprocessed_candidate"
        for company in run.companies
        if "deferred-willow.example" in company.domains
    )
    assert deferred.qualification == "unprocessed"
    assert deferred.score_earned is None
    assert deferred.score_applicable is None
    rendered = render_markdown(report)
    assert "offline fixture benchmark" in rendered
    assert "unmeasured" in rendered
    assert "production precision" in rendered
    assert f"{recall.value:.6f}" in rendered


def test_fixture_command_writes_the_report(tmp_path: Path) -> None:
    code = evaluation_main.main(["--dataset", DATASET_ID, "--output", str(tmp_path)])
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    markdown = (tmp_path / "report.md").read_text(encoding="utf-8")

    assert code == 0
    assert payload["live"] is False
    assert payload["dataset_id"] == "home_appliances_v1"
    assert all(row["live"] is False for row in payload["rows"])
    assert "live: false" in markdown.casefold() or "`false`" in markdown
