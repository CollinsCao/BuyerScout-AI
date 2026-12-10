"""Run fixture research and score it against gold labels.

Discovery receives the case research input and offline provider responses.
Gold labels are applied only after the run returns.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, cast
from uuid import UUID

from app.core.config import Settings
from app.domain.contracts import GeographicConstraint, IndustryPack, ProductInput
from app.evaluation.load import gold_view
from app.evaluation.metrics import (
    CitationView,
    ClaimPrediction,
    CompanyPrediction,
    GoldView,
    RolePrediction,
    RunView,
    SignalPrediction,
)
from app.evaluation.schema import EvaluationCase, EvaluationDataset, ProviderResponses, UsageValue
from app.evaluation.store import EvaluationStore
from app.industry.loader import default_industry_pack_dir, load_industry_pack
from app.providers.budget import BudgetLimits
from app.providers.contracts import (
    FetchRequest,
    FetchResponse,
    ProviderUsage,
    SearchRequest,
    SearchResponse,
    SearchResult,
)
from app.providers.registry import build_providers
from app.providers.retry import Clock
from app.workflow.domains import host_of, registrable_domain
from app.workflow.research import SessionOpener, run_research

FIXTURE_NOW = datetime(2026, 6, 1, tzinfo=UTC)


class PackHashError(RuntimeError):
    """The loaded industry pack is not the pack the dataset was labeled against."""


class OfflineModeError(RuntimeError):
    """Fixture evaluation refused a live or demo provider configuration."""


class FixedClock(Clock):
    """Monotonic clock the fixture can expire after a planned number of fetches."""

    def __init__(self) -> None:
        self.value = 0.0

    def monotonic(self) -> float:
        return self.value


@dataclass
class FixtureRun:
    """One offline case and the labels that were kept out of discovery."""

    observation: RunView
    searched_text: tuple[str, ...]
    fetched_urls: tuple[str, ...]


async def run_dataset(
    dataset: EvaluationDataset,
    *,
    pack: IndustryPack | None = None,
    now: datetime = FIXTURE_NOW,
) -> tuple[list[RunView], GoldView, IndustryPack]:
    """Run every case offline and return observations plus the unused gold view."""
    selected = pack or load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    if (
        selected.id != dataset.industry_pack_id
        or selected.content_hash != dataset.industry_pack_hash
    ):
        message = "industry pack hash does not match the evaluation dataset"
        raise PackHashError(message)
    observations: list[RunView] = []
    for case in dataset.cases:
        result = await run_case(case, selected, now)
        observations.append(result.observation)
    return observations, gold_view(dataset), selected


async def run_case(case: EvaluationCase, pack: IndustryPack, now: datetime) -> FixtureRun:
    """Execute one case. The gold object on the case is not read here."""
    clock = FixedClock()
    search = _ScriptedSearch(case.provider_responses, now)
    fetch = _ScriptedFetch(
        case.provider_responses,
        now,
        clock,
        case.research_input.expire_after_fetches,
    )
    settings = Settings(live_mode=False, demo_mode=False)
    if settings.live_mode or settings.demo_mode:
        message = "fixture evaluation cannot enable live or demo mode"
        raise OfflineModeError(message)
    limits = BudgetLimits(**case.research_input.budget)
    registry = build_providers(
        settings,
        search=search,
        fetch=fetch,
        limits=limits,
        clock=clock,
        jitter=lambda: 0.0,
    )
    if registry.mode != "fake":
        message = "fixture evaluation required fake provider mode"
        raise OfflineModeError(message)
    provider_run = registry.open_run(case.case_id, limits=limits)
    store = EvaluationStore(now)
    started = time.perf_counter()
    product = ProductInput(
        industry_id=pack.id,
        product_description=case.research_input.product_description,
        geography=GeographicConstraint(country="US", regions=case.research_input.regions),
        buyer_categories=list(case.research_input.buyer_categories),
    )
    await run_research(
        product=product,
        pack=pack,
        run=provider_run,
        sessions=cast(SessionOpener, store),
        now=now,
    )
    execution_ms = (time.perf_counter() - started) * 1000
    run_id = next(iter(store.runs))
    return FixtureRun(
        observation=_observation(
            case.case_id,
            store,
            run_id,
            fetch.documents,
            execution_ms=execution_ms,
        ),
        searched_text=tuple(call.query for call in search.calls),
        fetched_urls=tuple(fetch.calls),
    )


def _observation(
    case_id: str,
    store: EvaluationStore,
    run_id: UUID,
    documents: Mapping[str, str],
    *,
    execution_ms: float,
) -> RunView:
    record = store.runs[run_id]
    started = record.started_at or record.created_at
    finished = record.finished_at or started
    evidence_by_id = {item.id: item for item in store.evidence if item.run_id == run_id}
    companies: list[CompanyPrediction] = []
    claims: list[ClaimPrediction] = []
    citations: list[CitationView] = []
    signals: list[SignalPrediction] = []
    for row in store.run_companies:
        if row.run_id != run_id:
            continue
        company = store.companies[row.company_id]
        domains = tuple(
            domain for domain in (company.canonical_domain, *company.alternative_domains) if domain
        )
        primary = company.canonical_domain or ""
        companies.append(
            CompanyPrediction(
                company_id=str(company.id),
                domains=domains,
                qualification=row.qualification,
                score_earned=row.score_earned,
                score_applicable=row.score_applicable,
                roles=tuple(
                    RolePrediction(role_id=item.role, status=item.status)
                    for item in store.roles
                    if item.company_id == company.id and item.run_id == run_id
                ),
            )
        )
        for claim in store.claims:
            if claim.company_id != company.id or claim.run_id != run_id:
                continue
            claims.append(
                ClaimPrediction(
                    domain=primary,
                    claim_type=claim.claim_type,
                    value=claim.value,
                )
            )
            for evidence_id in claim.evidence_ids:
                evidence = evidence_by_id.get(evidence_id)
                if evidence is None:
                    continue
                citations.append(
                    CitationView(
                        company_domain=primary,
                        url=evidence.url,
                        excerpt=evidence.excerpt,
                        source_type=evidence.source_type,
                    )
                )
        for signal in store.signals:
            if signal.company_id != company.id or signal.run_id != run_id:
                continue
            evidence = evidence_by_id.get(signal.evidence_id)
            if evidence is None:
                continue
            signals.append(
                SignalPrediction(
                    directness=signal.directness,
                    signal_type=signal.signal_type,
                    evidence_url=evidence.url,
                )
            )
    usage = record.usage
    tokens_in = usage.get("llm_input_tokens")
    tokens_out = usage.get("llm_output_tokens")
    known = "llm_input_tokens" in usage and "llm_output_tokens" in usage
    document_domains = {url: registrable_domain(host_of(url) or "") or "" for url in documents}
    return RunView(
        case_id=case_id,
        started_at=started,
        finished_at=finished,
        companies=tuple(companies),
        claims=tuple(claims),
        citations=tuple(citations),
        documents=dict(documents),
        document_domains=document_domains,
        signals=tuple(signals),
        usage=UsageValue(
            search_calls=int(usage.get("search", 0)),
            page_fetches=int(usage.get("fetch", 0)),
            llm_calls=int(usage.get("llm", 0)),
            procurement_calls=int(usage.get("procurement", 0)),
            input_tokens=tokens_in if known else None,
            output_tokens=tokens_out if known else None,
            token_reason=None if known else "tokens_not_returned",
        ),
        execution_ms=execution_ms,
    )


class _ScriptedSearch:
    """Return the case's search batches and nothing from the gold file."""

    def __init__(self, responses: ProviderResponses, now: datetime) -> None:
        self.responses = responses
        self.now = now
        self.calls: list[SearchRequest] = []

    async def search(self, request: SearchRequest) -> SearchResponse:
        self.calls.append(request)
        index = len(self.calls) - 1
        batch = (
            self.responses.search_batches[index]
            if index < len(self.responses.search_batches)
            else []
        )
        results = [
            SearchResult(
                url=hit.url,
                title=hit.title,
                snippet=hit.snippet,
                provider="fake_search",
                provider_mode="fake",
                retrieved_at=self.now,
                rank=hit.rank,
            )
            for hit in batch[: request.limit]
        ]
        return SearchResponse(
            provider="fake_search",
            provider_mode="fake",
            query=request.query,
            results=results,
            usage=_usage("search"),
        )


class _ScriptedFetch:
    """Return the case's page bodies. A planned expiry defers later companies."""

    def __init__(
        self,
        responses: ProviderResponses,
        now: datetime,
        clock: FixedClock,
        expire_after_fetches: int | None,
    ) -> None:
        self.responses = responses
        self.now = now
        self.clock = clock
        self.expire_after_fetches = expire_after_fetches
        self.calls: list[str] = []
        self.documents: dict[str, str] = {}

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        self.calls.append(request.url)
        content = self.responses.pages.get(request.url, "Public page without labeled facts.")
        self.documents[request.url] = content
        if self.expire_after_fetches is not None and len(self.calls) >= self.expire_after_fetches:
            self.clock.value = 10_000.0
        return FetchResponse(
            requested_url=request.url,
            final_url=request.url,
            http_status=200,
            content_type="text/html",
            retrieved_at=self.now,
            content=content,
            provider="fake_fetch",
            provider_mode="fake",
            usage=_usage("fetch"),
        )


def _usage(operation: Literal["search", "fetch"]) -> ProviderUsage:
    return ProviderUsage(
        operation=operation,
        provider="fake",
        attempted=1,
        succeeded=1,
        failed=0,
    )
