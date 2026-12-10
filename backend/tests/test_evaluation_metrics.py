"""Negative cases for the metric formulas. A missing denominator is not a perfect score."""

from __future__ import annotations

from datetime import UTC, datetime

from app.evaluation.metrics import (
    CitationView,
    ClaimPrediction,
    CompanyPrediction,
    GoldView,
    PriceTable,
    RolePrediction,
    RunView,
    SignalPrediction,
    evaluate,
)
from app.evaluation.schema import UsageValue

NOW = datetime(2026, 6, 1, tzinfo=UTC)
_ROLES = ("importer", "competitor", "unknown")


def _usage() -> UsageValue:
    return UsageValue(
        search_calls=1,
        page_fetches=1,
        llm_calls=1,
        procurement_calls=0,
        token_reason="tokens_not_returned",
    )


def _company(
    domain: str,
    qualification: str = "qualified",
    *,
    earned: int | None = 70,
    applicable: int | None = 85,
    roles: tuple[tuple[str, str], ...] = (),
    company_id: str | None = None,
    domains: tuple[str, ...] | None = None,
) -> CompanyPrediction:
    return CompanyPrediction(
        company_id=company_id or domain,
        domains=domains if domains is not None else (domain,),
        qualification=qualification,
        score_earned=earned,
        score_applicable=applicable,
        roles=tuple(RolePrediction(role_id=role_id, status=status) for role_id, status in roles),
    )


def _run(
    companies: tuple[CompanyPrediction, ...] = (),
    *,
    case_id: str = "case",
    claims: tuple[ClaimPrediction, ...] = (),
    citations: tuple[CitationView, ...] = (),
    documents: dict[str, str] | None = None,
    document_domains: dict[str, str] | None = None,
    signals: tuple[SignalPrediction, ...] = (),
    started: datetime = NOW,
    finished: datetime = NOW,
) -> RunView:
    return RunView(
        case_id=case_id,
        started_at=started,
        finished_at=finished,
        companies=companies,
        claims=claims,
        citations=citations,
        documents=documents or {},
        document_domains=document_domains or {},
        signals=signals,
        usage=_usage(),
    )


def _by_name(rows: list[object], metric: str) -> list[object]:
    return [row for row in rows if row.metric == metric]


def test_missing_labels_do_not_become_a_perfect_score() -> None:
    companies = tuple(_company(f"buyer-{index}.example") for index in range(10))
    rows = evaluate(
        [_run(companies)],
        GoldView(buyers=None, roles=None, clusters=None, claims=None, signals=None),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    for name in (
        "precision_at_5",
        "precision_available",
        "recall",
        "buyer_role_exact_set_accuracy",
        "claim_support",
        "duplicate_rate",
        "false_merge_count",
        "buying_signal_precision_by_directness",
    ):
        matched = _by_name(rows, name)
        assert matched
        assert all(row.value is None and row.reason == "labels_absent" for row in matched)  # type: ignore[attr-defined]


def test_no_qualified_companies_is_not_perfect_precision_or_cost() -> None:
    rows = evaluate(
        [_run((_company("buyer.example", "unqualified", earned=10, applicable=85),))],
        GoldView(
            buyers={"buyer.example": True}, roles={}, clusters=None, claims={}, signals=frozenset()
        ),
        pack_roles=_ROLES,
        live=False,
        prices=PriceTable(
            effective_date="2026-06-01",
            search_call_usd=0.01,
            fetch_call_usd=0.0,
            llm_call_usd=0.0,
        ),
    )
    precision = _by_name(rows, "precision_at_5")[0]
    available = _by_name(rows, "precision_available")[0]
    cost = _by_name(rows, "cost_per_qualified_buyer")[0]
    dollar = _by_name(rows, "dollar_cost")[0]
    assert precision.value is None and precision.reason == "no_qualified_companies"  # type: ignore[attr-defined]
    assert available.value is None and available.reason == "no_qualified_companies"  # type: ignore[attr-defined]
    assert cost.value is None and cost.reason == "no_qualified_companies"  # type: ignore[attr-defined]
    assert dollar.value == 0.01 and dollar.reason is None  # type: ignore[attr-defined]


def test_fewer_than_five_or_ten_qualified_companies_are_insufficient() -> None:
    companies = tuple(_company(f"buyer-{index}.example") for index in range(3))
    buyers = {company.domains[0]: True for company in companies}
    rows = evaluate(
        [_run(companies)],
        GoldView(buyers=buyers, roles={}, clusters=None, claims={}, signals=frozenset()),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    at_5 = _by_name(rows, "precision_at_5")[0]
    at_10 = _by_name(rows, "precision_at_10")[0]
    available = _by_name(rows, "precision_available")[0]
    assert at_5.value is None and at_5.reason == "insufficient_k"  # type: ignore[attr-defined]
    assert at_10.value is None and at_10.reason == "insufficient_k"  # type: ignore[attr-defined]
    assert available.value == 1.0  # type: ignore[attr-defined]
    assert available.available_count == 3  # type: ignore[attr-defined]


def test_zero_citations_snippet_only_and_wrong_company_evidence() -> None:
    empty = evaluate(
        [_run()],
        GoldView(buyers={}, roles={}, clusters=None, claims={}, signals=frozenset()),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    integrity = _by_name(empty, "evidence_integrity")[0]
    assert integrity.value is None and integrity.reason == "no_citations"  # type: ignore[attr-defined]

    snippet = CitationView(
        company_domain="buyer.example",
        url="https://buyer.example/hit",
        excerpt="buyer-role: importer",
        source_type="search_snippet",
    )
    snippet_rows = evaluate(
        [
            _run(
                citations=(snippet,),
                documents={"https://buyer.example/hit": "buyer-role: importer"},
                document_domains={"https://buyer.example/hit": "buyer.example"},
            )
        ],
        GoldView(buyers={}, roles={}, clusters=None, claims={}, signals=frozenset()),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    snippet_integrity = _by_name(snippet_rows, "evidence_integrity")[0]
    assert snippet_integrity.value == 0.0  # type: ignore[attr-defined]

    wrong = CitationView(
        company_domain="buyer.example",
        url="https://other.example/page",
        excerpt="company-name: Other",
        source_type="page_extract",
    )
    wrong_rows = evaluate(
        [
            _run(
                citations=(wrong,),
                documents={"https://other.example/page": "company-name: Other"},
                document_domains={"https://other.example/page": "other.example"},
            )
        ],
        GoldView(buyers={}, roles={}, clusters=None, claims={}, signals=frozenset()),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    wrong_integrity = _by_name(wrong_rows, "evidence_integrity")[0]
    assert wrong_integrity.value == 0.0  # type: ignore[attr-defined]


def test_price_table_absence_and_false_merges_and_duplicate_domains() -> None:
    priced = evaluate(
        [_run()],
        GoldView(buyers={}, roles={}, clusters=None, claims={}, signals=frozenset()),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    dollar = _by_name(priced, "dollar_cost")[0]
    per_buyer = _by_name(priced, "cost_per_qualified_buyer")[0]
    assert dollar.value is None and dollar.reason == "price_table_absent"  # type: ignore[attr-defined]
    assert per_buyer.value is None and per_buyer.reason == "price_table_absent"  # type: ignore[attr-defined]

    merged = evaluate(
        [
            _run(
                (
                    _company(
                        "a.example",
                        domains=("a.example", "b.example"),
                        company_id="merged",
                    ),
                )
            )
        ],
        GoldView(
            buyers={"a.example": True, "b.example": True},
            roles={},
            clusters=(frozenset({"a.example"}), frozenset({"b.example"})),
            claims={},
            signals=frozenset(),
        ),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    false_merges = _by_name(merged, "false_merge_count")[0]
    assert false_merges.value == 1  # type: ignore[attr-defined]

    duplicated = evaluate(
        [
            _run(
                (
                    _company("same.example", company_id="one"),
                    _company("same.example", company_id="two"),
                )
            )
        ],
        GoldView(
            buyers={"same.example": True},
            roles={},
            clusters=(frozenset({"same.example"}),),
            claims={},
            signals=frozenset(),
        ),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    rate = _by_name(duplicated, "duplicate_rate")[0]
    assert rate.value == 1.0  # type: ignore[attr-defined]
    assert rate.reason is None  # type: ignore[attr-defined]


def test_unsupported_claims_silence_and_unprocessed_scores() -> None:
    claim_rows = evaluate(
        [
            _run(
                claims=(
                    ClaimPrediction(
                        domain="quartz.example",
                        claim_type="us_presence",
                        value="verified",
                    ),
                )
            )
        ],
        GoldView(
            buyers={},
            roles={},
            clusters=None,
            claims={("quartz.example", "us_presence", "verified"): False},
            signals=frozenset(),
        ),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    support = _by_name(claim_rows, "claim_support")[0]
    assert support.value == 0.0  # type: ignore[attr-defined]

    silent = evaluate(
        [_run()],
        GoldView(buyers={}, roles={}, clusters=None, claims={}, signals=frozenset()),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    signals = _by_name(silent, "buying_signal_precision_by_directness")
    assert signals
    assert all(row.value is None and row.reason == "no_predictions" for row in signals)  # type: ignore[attr-defined]

    rows = evaluate(
        [
            _run(
                (
                    _company("scored.example", roles=(("importer", "verified"),)),
                    _company(
                        "deferred.example",
                        "unprocessed",
                        earned=None,
                        applicable=None,
                        roles=(),
                    ),
                )
            )
        ],
        GoldView(
            buyers={"scored.example": True, "deferred.example": True},
            roles={
                "scored.example": frozenset({"importer"}),
                "deferred.example": frozenset({"distributor"}),
            },
            clusters=None,
            claims={},
            signals=frozenset(),
        ),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    available = _by_name(rows, "precision_available")[0]
    assert available.available_count == 1  # type: ignore[attr-defined]
    assert available.value == 1.0  # type: ignore[attr-defined]
    recall = _by_name(rows, "recall")[0]
    qualified_recall = _by_name(rows, "qualified_buyer_recall")[0]
    assert recall.value == 1.0  # type: ignore[attr-defined]
    assert qualified_recall.value == 0.5  # type: ignore[attr-defined]
    assert qualified_recall.numerator == 1  # type: ignore[attr-defined]
    assert qualified_recall.denominator == 2  # type: ignore[attr-defined]


def test_live_recall_stays_open_world_and_inferred_roles_are_excluded() -> None:
    rows = evaluate(
        [
            _run(
                (
                    _company(
                        "buyer.example",
                        roles=(("importer", "inferred"),),
                    ),
                )
            )
        ],
        GoldView(
            buyers={"buyer.example": True},
            roles={"buyer.example": frozenset({"importer"})},
            clusters=None,
            claims={},
            signals=frozenset(),
        ),
        pack_roles=_ROLES,
        live=True,
        prices=None,
    )
    recall = _by_name(rows, "recall")[0]
    qualified_recall = _by_name(rows, "qualified_buyer_recall")[0]
    accuracy = _by_name(rows, "buyer_role_exact_set_accuracy")[0]
    assert recall.value is None and recall.reason == "open_world"  # type: ignore[attr-defined]
    assert qualified_recall.value is None and qualified_recall.reason == "open_world"  # type: ignore[attr-defined]
    assert accuracy.value == 0.0  # type: ignore[attr-defined]


def test_pooled_precision_does_not_hide_a_short_case() -> None:
    rows = evaluate(
        [
            _run(
                tuple(_company(f"buyer-{index}.example") for index in range(5)),
                case_id="full",
            ),
            _run((_company("only.example"),), case_id="short"),
        ],
        GoldView(
            buyers={f"buyer-{index}.example": True for index in range(5)} | {"only.example": False},
            roles={},
            clusters=None,
            claims={},
            signals=frozenset(),
        ),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    pooled = _by_name(rows, "precision_at_5")[0]
    short = next(
        row
        for row in rows
        if row.metric == "precision_at_5" and row.case_id == "short"  # type: ignore[attr-defined]
    )
    macro = next(
        row
        for row in rows
        if row.metric == "precision_at_5" and row.aggregation == "macro"  # type: ignore[attr-defined]
    )
    assert pooled.aggregation == "pooled"  # type: ignore[attr-defined]
    assert pooled.numerator == 5 and pooled.denominator == 5  # type: ignore[attr-defined]
    assert short.value is None and short.reason == "insufficient_k"  # type: ignore[attr-defined]
    assert macro.value == 1.0  # type: ignore[attr-defined]
    assert macro.denominator == 1  # type: ignore[attr-defined]


def test_duplicate_rate_denominator_is_the_labeled_cluster_count() -> None:
    rows = evaluate(
        [
            _run(
                (
                    _company("harbor-a.example", company_id="one"),
                    _company("harbor-b.example", company_id="two"),
                    _company("unrelated.example", company_id="three"),
                )
            )
        ],
        GoldView(
            buyers={
                "harbor-a.example": True,
                "harbor-b.example": True,
                "unrelated.example": True,
            },
            roles={},
            clusters=(
                frozenset({"harbor-a.example", "harbor-b.example"}),
                frozenset({"missing-a.example", "missing-b.example"}),
            ),
            claims={},
            signals=frozenset(),
        ),
        pack_roles=_ROLES,
        live=False,
        prices=None,
    )
    rate = _by_name(rows, "duplicate_rate")[0]
    merges = _by_name(rows, "false_merge_count")[0]
    assert rate.numerator == 0  # type: ignore[attr-defined]
    assert rate.denominator == 2  # type: ignore[attr-defined]
    assert rate.value == 0.0  # type: ignore[attr-defined]
    assert merges.value == 0  # type: ignore[attr-defined]
