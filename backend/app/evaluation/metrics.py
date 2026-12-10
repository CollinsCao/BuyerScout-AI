"""Metric calculations from docs/EVALUATION.md.

A missing denominator is null with a reason. It is not zero and it is not one.
Live recall is null with reason open_world. This module does not call a provider.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from fractions import Fraction
from typing import Literal

from app.evaluation.schema import UsageValue
from app.workflow.scoring import rank_companies

Directness = Literal["direct", "indirect", "inferred"]
Aggregation = Literal["pooled", "per_case", "macro", "diagnostic"]
_DIRECTNESS: tuple[Directness, ...] = ("direct", "indirect", "inferred")
_RETRIEVED_SOURCES = frozenset({"page_extract", "procurement_notice"})


@dataclass(frozen=True)
class RolePrediction:
    """One predicted role. Inferred roles are ignored by the verified-set metrics."""

    role_id: str
    status: str


@dataclass(frozen=True)
class CompanyPrediction:
    """One predicted company. Unprocessed rows keep null scores."""

    company_id: str
    domains: tuple[str, ...]
    qualification: str
    score_earned: int | None
    score_applicable: int | None
    roles: tuple[RolePrediction, ...]


@dataclass(frozen=True)
class ClaimPrediction:
    """A predicted claim identified by domain, type, and value."""

    domain: str
    claim_type: str
    value: str


@dataclass(frozen=True)
class CitationView:
    """One citation the integrity check can see."""

    company_domain: str
    url: str
    excerpt: str
    source_type: str


@dataclass(frozen=True)
class SignalPrediction:
    """One emitted buying signal."""

    directness: str
    signal_type: str
    evidence_url: str


@dataclass(frozen=True)
class RunView:
    """Observed output of one research run. Gold labels are not stored here."""

    case_id: str
    started_at: datetime
    finished_at: datetime
    companies: tuple[CompanyPrediction, ...]
    claims: tuple[ClaimPrediction, ...]
    citations: tuple[CitationView, ...]
    documents: Mapping[str, str]
    document_domains: Mapping[str, str]
    signals: tuple[SignalPrediction, ...]
    usage: UsageValue
    execution_ms: float | None = None


@dataclass(frozen=True)
class GoldView:
    """Independent labels. None means that label family was not supplied."""

    buyers: Mapping[str, bool] | None
    roles: Mapping[str, frozenset[str]] | None
    clusters: tuple[frozenset[str], ...] | None
    claims: Mapping[tuple[str, str, str], bool] | None
    signals: frozenset[tuple[str, str]] | None


@dataclass(frozen=True)
class PriceTable:
    """A caller-supplied price table. The repository does not check one in."""

    effective_date: str
    search_call_usd: float
    fetch_call_usd: float
    llm_call_usd: float
    input_token_usd: float | None = None
    output_token_usd: float | None = None


@dataclass(frozen=True)
class MetricResult:
    """A calculated row before dataset metadata is attached."""

    metric: str
    value: float | int | UsageValue | None
    unit: str
    reason: str | None = None
    available_count: int | None = None
    case_id: str | None = None
    role: str | None = None
    directness: str | None = None
    measure: Literal["precision", "recall"] | None = None
    numerator: int | None = None
    denominator: int | None = None
    aggregation: Aggregation = "pooled"


def evaluate(
    runs: Sequence[RunView],
    gold: GoldView,
    *,
    pack_roles: Sequence[str],
    live: bool,
    prices: PriceTable | None,
) -> list[MetricResult]:
    """Calculate every required metric. Live recall stays open-world."""
    qualified = _qualified(runs)
    per_case = _per_case_precision(runs, gold)
    rows = [
        _precision_at(5, qualified, gold),
        _precision_at(10, qualified, gold),
        _precision_available(qualified, gold),
        *per_case,
        _macro("precision_at_5", per_case),
        _macro("precision_at_10", per_case),
        _macro("precision_available", per_case),
        _recall(runs, gold, live=live),
        _qualified_buyer_recall(runs, gold, live=live),
        _role_accuracy(runs, gold),
    ]
    rows.extend(_per_role(runs, gold, pack_roles))
    rows.append(_evidence_integrity(runs))
    rows.append(_claim_support(runs, gold))
    rows.extend(_duplicates(runs, gold))
    rows.extend(_signal_precision(runs, gold))
    rows.extend(_latency(runs))
    rows.extend(_execution(runs))
    usage = _usage(runs)
    rows.append(MetricResult(metric="provider_usage", value=usage, unit="count", reason=None))
    cost, cost_reason = _dollar_cost(usage, prices)
    rows.append(MetricResult(metric="dollar_cost", value=cost, unit="usd", reason=cost_reason))
    rows.append(_cost_per_buyer(cost, cost_reason, len(qualified)))
    return rows


def _qualified(runs: Sequence[RunView]) -> list[CompanyPrediction]:
    """Rank scored qualified companies. Null scores and unprocessed rows stay out."""
    pooled: list[CompanyPrediction] = []
    for run in runs:
        for company in run.companies:
            if company.qualification != "qualified":
                continue
            if company.score_earned is None or company.score_applicable is None:
                continue
            if company.score_applicable <= 0 or not company.domains:
                continue
            pooled.append(company)
    return rank_companies(
        pooled,
        earned=lambda item: item.score_earned or 0,
        applicable=lambda item: item.score_applicable or 0,
        domain=lambda item: item.domains[0],
        company_id=lambda item: item.company_id,
    )


def _precision_at(
    k: int,
    qualified: Sequence[CompanyPrediction],
    gold: GoldView,
) -> MetricResult:
    name = f"precision_at_{k}"
    if not qualified:
        return _null(name, "no_qualified_companies", "ratio")
    if len(qualified) < k:
        return _null(name, "insufficient_k", "ratio", denominator=len(qualified))
    return _precision(name, qualified[:k], gold, available_count=None)


def _precision_available(
    qualified: Sequence[CompanyPrediction],
    gold: GoldView,
) -> MetricResult:
    if not qualified:
        return _null("precision_available", "no_qualified_companies", "ratio", available_count=0)
    return _precision(
        "precision_available",
        qualified,
        gold,
        available_count=len(qualified),
    )


def _per_case_precision(runs: Sequence[RunView], gold: GoldView) -> list[MetricResult]:
    """Score each research request on its own. A short list stays insufficient_k."""
    rows: list[MetricResult] = []
    for run in runs:
        qualified = _qualified([run])
        for row in (
            _precision_at(5, qualified, gold),
            _precision_at(10, qualified, gold),
            _precision_available(qualified, gold),
        ):
            rows.append(replace(row, case_id=run.case_id, aggregation="per_case"))
    return rows


def _macro(metric: str, rows: Sequence[MetricResult]) -> MetricResult:
    """Unweighted mean of the per-case rows that have a denominator."""
    selected = [row for row in rows if row.metric == metric and isinstance(row.value, int | float)]
    if not selected:
        case_rows = [row for row in rows if row.metric == metric]
        if any(row.reason == "labels_absent" for row in case_rows):
            reason = "labels_absent"
        elif any(row.reason == "insufficient_k" for row in case_rows):
            reason = "insufficient_k"
        else:
            reason = "no_qualified_companies"
        return _null(metric, reason, "ratio", aggregation="macro")
    return MetricResult(
        metric=metric,
        value=sum(float(row.value) for row in selected if isinstance(row.value, int | float))
        / len(selected),
        unit="ratio",
        aggregation="macro",
        available_count=len(selected),
        denominator=len(selected),
    )


def _precision(
    name: str,
    companies: Sequence[CompanyPrediction],
    gold: GoldView,
    *,
    available_count: int | None,
) -> MetricResult:
    if gold.buyers is None:
        return _null(name, "labels_absent", "ratio", available_count=available_count)
    unlabeled = [
        company.domains[0] for company in companies if company.domains[0] not in gold.buyers
    ]
    if unlabeled:
        return _null(name, "labels_absent", "ratio", available_count=available_count)
    hits = sum(1 for company in companies if gold.buyers[company.domains[0]])
    return _ratio(
        name,
        hits,
        len(companies),
        available_count=available_count,
    )


def _recall(runs: Sequence[RunView], gold: GoldView, *, live: bool) -> MetricResult:
    if live:
        return _null("recall", "open_world", "ratio")
    if gold.buyers is None:
        return _null("recall", "labels_absent", "ratio")
    relevant = [domain for domain, flag in gold.buyers.items() if flag]
    if not relevant:
        return _null("recall", "labels_absent", "ratio")
    returned: set[str] = set()
    for run in runs:
        for company in run.companies:
            returned.update(company.domains)
    hits = sum(1 for domain in relevant if domain in returned)
    return _ratio("recall", hits, len(relevant))


def _qualified_buyer_recall(runs: Sequence[RunView], gold: GoldView, *, live: bool) -> MetricResult:
    """Relevant domains that a qualified company carries. Discovery recall stays separate."""
    if live:
        return _null("qualified_buyer_recall", "open_world", "ratio")
    if gold.buyers is None:
        return _null("qualified_buyer_recall", "labels_absent", "ratio")
    relevant = [domain for domain, flag in gold.buyers.items() if flag]
    if not relevant:
        return _null("qualified_buyer_recall", "labels_absent", "ratio")
    qualified_domains: set[str] = set()
    for company in _qualified(runs):
        qualified_domains.update(company.domains)
    hits = sum(1 for domain in relevant if domain in qualified_domains)
    return _ratio("qualified_buyer_recall", hits, len(relevant))


def _role_accuracy(runs: Sequence[RunView], gold: GoldView) -> MetricResult:
    if gold.roles is None or not gold.roles:
        return _null("buyer_role_exact_set_accuracy", "labels_absent", "ratio")
    if _unlabeled_role_predictions(runs, gold):
        return _null("buyer_role_exact_set_accuracy", "labels_absent", "ratio")
    hits = sum(
        1 for domain, expected in gold.roles.items() if _verified_roles(runs, domain) == expected
    )
    return _ratio("buyer_role_exact_set_accuracy", hits, len(gold.roles))


def _per_role(
    runs: Sequence[RunView],
    gold: GoldView,
    pack_roles: Sequence[str],
) -> list[MetricResult]:
    rows: list[MetricResult] = []
    missing = gold.roles is None or not gold.roles or _unlabeled_role_predictions(runs, gold)
    for role_id in pack_roles:
        if missing:
            rows.append(
                _null(
                    "per_role_precision_and_recall",
                    "labels_absent",
                    "ratio",
                    role=role_id,
                    measure="precision",
                )
            )
            rows.append(
                _null(
                    "per_role_precision_and_recall",
                    "labels_absent",
                    "ratio",
                    role=role_id,
                    measure="recall",
                )
            )
            continue
        assert gold.roles is not None
        gold_count = sum(1 for roles in gold.roles.values() if role_id in roles)
        predicted_count = sum(
            1 for domain in gold.roles if role_id in _verified_roles(runs, domain)
        )
        true_positives = sum(
            1
            for domain, roles in gold.roles.items()
            if role_id in roles and role_id in _verified_roles(runs, domain)
        )
        if predicted_count == 0:
            rows.append(
                _null(
                    "per_role_precision_and_recall",
                    "no_predictions",
                    "ratio",
                    role=role_id,
                    measure="precision",
                )
            )
        else:
            rows.append(
                _ratio(
                    "per_role_precision_and_recall",
                    true_positives,
                    predicted_count,
                    role=role_id,
                    measure="precision",
                )
            )
        if gold_count == 0:
            rows.append(
                _null(
                    "per_role_precision_and_recall",
                    "labels_absent",
                    "ratio",
                    role=role_id,
                    measure="recall",
                )
            )
        else:
            rows.append(
                _ratio(
                    "per_role_precision_and_recall",
                    true_positives,
                    gold_count,
                    role=role_id,
                    measure="recall",
                )
            )
    return rows


def _evidence_integrity(runs: Sequence[RunView]) -> MetricResult:
    citations = [citation for run in runs for citation in run.citations]
    if not citations:
        return _null("evidence_integrity", "no_citations", "ratio")
    documents_present = any(run.documents for run in runs)
    if not documents_present:
        return _null(
            "evidence_integrity", "document_not_stored", "ratio", denominator=len(citations)
        )
    intact = 0
    for run in runs:
        for citation in run.citations:
            document = run.documents.get(citation.url)
            if citation.source_type not in _RETRIEVED_SOURCES:
                continue
            if document is None or citation.excerpt not in document:
                continue
            if run.document_domains.get(citation.url) != citation.company_domain:
                continue
            intact += 1
    return _ratio("evidence_integrity", intact, len(citations))


def _claim_support(runs: Sequence[RunView], gold: GoldView) -> MetricResult:
    if gold.claims is None:
        return _null("claim_support", "labels_absent", "ratio")
    claims = [claim for run in runs for claim in run.claims]
    if not claims:
        return _null("claim_support", "no_predictions", "ratio")
    supported = 0
    for claim in claims:
        key = (claim.domain, claim.claim_type, claim.value)
        if key not in gold.claims:
            return _null("claim_support", "labels_absent", "ratio")
        if gold.claims[key]:
            supported += 1
    return _ratio("claim_support", supported, len(claims))


def _duplicates(runs: Sequence[RunView], gold: GoldView) -> list[MetricResult]:
    if gold.clusters is None or not gold.clusters:
        return [
            _null("duplicate_rate", "labels_absent", "ratio"),
            _null("false_merge_count", "labels_absent", "count"),
        ]
    companies = [company for run in runs for company in run.companies if company.domains]
    false_merges = 0
    matched = 0
    for company in companies:
        domains = set(company.domains)
        clusters = sum(1 for cluster in gold.clusters if domains & cluster)
        if clusters == 0:
            continue
        matched += 1
        if clusters > 1:
            false_merges += clusters - 1
    extra = matched - len(gold.clusters)
    return [
        _ratio("duplicate_rate", extra, len(gold.clusters)),
        MetricResult(
            metric="false_merge_count",
            value=false_merges,
            unit="count",
            numerator=false_merges,
            denominator=len(gold.clusters),
        ),
    ]


def _signal_precision(runs: Sequence[RunView], gold: GoldView) -> list[MetricResult]:
    rows: list[MetricResult] = []
    emitted = [signal for run in runs for signal in run.signals]
    for directness in _DIRECTNESS:
        name = "buying_signal_precision_by_directness"
        group = [signal for signal in emitted if signal.directness == directness]
        if gold.signals is None:
            rows.append(_null(name, "labels_absent", "ratio", directness=directness))
            continue
        if not group:
            rows.append(_null(name, "no_predictions", "ratio", directness=directness))
            continue
        hits = sum(
            1 for signal in group if (signal.signal_type, signal.evidence_url) in gold.signals
        )
        rows.append(_ratio(name, hits, len(group), directness=directness))
    return rows


def _latency(runs: Sequence[RunView]) -> list[MetricResult]:
    if not runs:
        return [
            _null("per_run_latency_ms", "no_runs", "ms"),
            _null("median_latency_ms", "no_runs", "ms"),
        ]
    samples: list[float] = []
    rows: list[MetricResult] = []
    for run in runs:
        delta = run.finished_at - run.started_at
        millis = delta.total_seconds() * 1000
        if millis < 0:
            rows.append(_null("per_run_latency_ms", "clock_inverted", "ms", case_id=run.case_id))
            continue
        samples.append(millis)
        rows.append(
            MetricResult(
                metric="per_run_latency_ms",
                value=millis,
                unit="ms",
                case_id=run.case_id,
            )
        )
    if not samples:
        rows.append(_null("median_latency_ms", "clock_inverted", "ms"))
        return rows
    rows.append(MetricResult(metric="median_latency_ms", value=_median(samples), unit="ms"))
    return rows


def _execution(runs: Sequence[RunView]) -> list[MetricResult]:
    """Local monotonic time for the fixture process. It is not the stored clock."""
    measured = [run for run in runs if run.execution_ms is not None]
    if not measured:
        return []
    samples = [run.execution_ms for run in measured if run.execution_ms is not None]
    rows = [
        MetricResult(
            metric="fixture_execution_ms",
            value=run.execution_ms,
            unit="ms",
            case_id=run.case_id,
            aggregation="diagnostic",
        )
        for run in measured
    ]
    rows.append(
        MetricResult(
            metric="fixture_execution_ms",
            value=_median(samples),
            unit="ms",
            aggregation="diagnostic",
        )
    )
    return rows


def _usage(runs: Sequence[RunView]) -> UsageValue:
    if not runs:
        return UsageValue(
            search_calls=0,
            page_fetches=0,
            llm_calls=0,
            procurement_calls=0,
            token_reason="tokens_not_returned",
        )
    tokens_known = all(
        run.usage.input_tokens is not None and run.usage.output_tokens is not None for run in runs
    )
    return UsageValue(
        search_calls=sum(run.usage.search_calls for run in runs),
        page_fetches=sum(run.usage.page_fetches for run in runs),
        llm_calls=sum(run.usage.llm_calls for run in runs),
        procurement_calls=sum(run.usage.procurement_calls for run in runs),
        input_tokens=sum(run.usage.input_tokens or 0 for run in runs) if tokens_known else None,
        output_tokens=sum(run.usage.output_tokens or 0 for run in runs) if tokens_known else None,
        token_reason=None if tokens_known else "tokens_not_returned",
    )


def _dollar_cost(
    usage: UsageValue,
    prices: PriceTable | None,
) -> tuple[float | None, str | None]:
    if prices is None or not prices.effective_date.strip():
        return None, "price_table_absent"
    if (prices.input_token_usd is not None or prices.output_token_usd is not None) and (
        usage.input_tokens is None or usage.output_tokens is None
    ):
        return None, "tokens_not_returned"
    amount = (
        usage.search_calls * prices.search_call_usd
        + usage.page_fetches * prices.fetch_call_usd
        + usage.llm_calls * prices.llm_call_usd
    )
    if prices.input_token_usd is not None and usage.input_tokens is not None:
        amount += usage.input_tokens * prices.input_token_usd
    if prices.output_token_usd is not None and usage.output_tokens is not None:
        amount += usage.output_tokens * prices.output_token_usd
    return amount, None


def _cost_per_buyer(
    cost: float | None,
    cost_reason: str | None,
    qualified_count: int,
) -> MetricResult:
    if cost is None:
        return _null("cost_per_qualified_buyer", cost_reason or "price_table_absent", "usd")
    if qualified_count <= 0:
        return _null("cost_per_qualified_buyer", "no_qualified_companies", "usd")
    return MetricResult(
        metric="cost_per_qualified_buyer",
        value=cost / qualified_count,
        unit="usd",
        numerator=None,
        denominator=qualified_count,
    )


def _verified_roles(runs: Sequence[RunView], domain: str) -> frozenset[str]:
    found: set[str] = set()
    for run in runs:
        for company in run.companies:
            if domain not in company.domains:
                continue
            found.update(role.role_id for role in company.roles if role.status == "verified")
    return frozenset(found)


def _unlabeled_role_predictions(runs: Sequence[RunView], gold: GoldView) -> bool:
    if gold.roles is None:
        return True
    for run in runs:
        for company in run.companies:
            verified = [role.role_id for role in company.roles if role.status == "verified"]
            if verified and not any(domain in gold.roles for domain in company.domains):
                return True
    return False


def _median(samples: Sequence[float]) -> float:
    ordered = sorted(samples)
    midpoint = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[midpoint]
    return float(Fraction(ordered[midpoint - 1] + ordered[midpoint]) / 2)


def _ratio(
    metric: str,
    numerator: int,
    denominator: int,
    *,
    available_count: int | None = None,
    role: str | None = None,
    directness: str | None = None,
    measure: Literal["precision", "recall"] | None = None,
    aggregation: Aggregation = "pooled",
) -> MetricResult:
    if denominator == 0:
        message = f"{metric} refused a zero denominator"
        raise ValueError(message)
    return MetricResult(
        metric=metric,
        value=float(Fraction(numerator, denominator)),
        unit="ratio",
        available_count=available_count,
        role=role,
        directness=directness,
        measure=measure,
        numerator=numerator,
        denominator=denominator,
        aggregation=aggregation,
    )


def _null(
    metric: str,
    reason: str,
    unit: str,
    *,
    available_count: int | None = None,
    case_id: str | None = None,
    role: str | None = None,
    directness: str | None = None,
    measure: Literal["precision", "recall"] | None = None,
    denominator: int | None = None,
    aggregation: Aggregation = "pooled",
) -> MetricResult:
    return MetricResult(
        metric=metric,
        value=None,
        unit=unit,
        reason=reason,
        available_count=available_count,
        case_id=case_id,
        role=role,
        directness=directness,
        measure=measure,
        denominator=denominator,
        aggregation=aggregation,
    )
