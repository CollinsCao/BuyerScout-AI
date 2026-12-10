"""One LangGraph research run. Provider calls stay outside database transactions."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from collections.abc import Callable, Hashable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, Protocol
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker
from typing_extensions import TypedDict

from app.domain.contracts import (
    BuyerRole,
    IdealCustomerProfile,
    IndustryPack,
    ProductInput,
    SearchPlan,
    SearchQuery,
)
from app.domain.targeting import generate_targeting
from app.persistence.records import (
    ClaimStatus,
    ClaimType,
    NewBuyingSignal,
    NewClaim,
    NewCompany,
    NewCompanyRole,
    NewEvidence,
    NewResearchRun,
    NewRunCompany,
    ProvenanceRecord,
    UsPresence,
)
from app.persistence.store import ResearchStore
from app.persistence.store import transaction as open_transaction
from app.providers.contracts import (
    ProcurementNotice,
    ProcurementRequest,
    SearchRequest,
    SearchResult,
)
from app.providers.errors import ProviderError
from app.providers.llm import LlmMessage, StructuredCompletion
from app.providers.registry import ProviderRun
from app.workflow.content import assess_content
from app.workflow.domains import company_key, host_of, normalized_name, registrable_domain
from app.workflow.extraction import (
    CandidateExtraction,
    CompanyExtraction,
    Presence,
    SignalFact,
    facts_are_supported,
    provider_urls,
)
from app.workflow.fetch_diagnostics import diagnose_fetch_failure
from app.workflow.live_facts import (
    apply_cross_page_conflicts,
    supporting_text,
    verify_live_extraction,
)
from app.workflow.scoring import (
    CompanyScore,
    CompanyScoreInput,
    ScoreClaim,
    ScoreEvidence,
    ScoreRole,
    ScoreSignal,
    rank_companies,
    score_company,
)
from app.workflow.sources import (
    accept_organization_names,
    classify_source,
    extract_leads,
    name_normalization_notes,
    normalize_query,
)

os.environ.setdefault("LANGSMITH_TRACING", "false")
os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")

_VERIFIED_SOURCES = frozenset({"page_extract", "procurement_notice"})
_COMMERCIAL_INTENTS = (
    "wholesale_catalog",
    "distributor_listing",
    "dealer_network",
    "wholesale_account",
    "supplier_partnership",
    "private_label",
    "distribution_operations",
    "purchasing_organization",
    "role_search",
)


class ResearchState(TypedDict, total=False):
    """Control fields only. Page bodies and credentials stay out of this state."""

    stop_reason: str


class SessionOpener(Protocol):
    """Opens a short transaction. The body must not await a provider."""

    def transaction(self) -> AbstractContextManager[ResearchStore]:
        """Yield a store and commit when the body returns."""


@dataclass
class RankedCompany:
    """One persisted company and the points behind its decision."""

    company_id: UUID
    domain: str | None
    name: str
    qualification: str
    earned: int
    applicable: int
    components: dict[str, int]
    roles: list[str]


@dataclass
class ResearchOutcome:
    """The terminal view of one offline research run."""

    run_id: UUID
    status: str
    stop_reason: str
    iteration: int
    companies: list[RankedCompany]
    qualified: list[RankedCompany]
    errors: list[str]
    discarded: list[str]
    executed_queries: list[str]
    iteration_feedback: list[dict[str, str]] = field(default_factory=list)


@dataclass
class _Page:
    url: str
    excerpt: str
    content_hash: str
    retrieved_at: datetime
    http_status: int
    provider: str
    source_type: Literal["page_extract", "procurement_notice"] = "page_extract"
    evidence_id: UUID | None = None
    content_quality: str = "unassessed"


@dataclass
class _PendingClaim:
    claim_type: ClaimType
    value: str
    status: ClaimStatus
    page_index: int | None


@dataclass
class _FetchFailure:
    url: str
    error_category: str
    http_status: int | None
    robots_outcome: str
    redirect_outcome: str
    attempt_count: int
    elapsed_ms: int
    retryable: bool


@dataclass
class _Company:
    key: str
    domain: str | None
    name: str
    urls: list[str] = field(default_factory=list)
    snippets: list[str] = field(default_factory=list)
    pages: list[_Page] = field(default_factory=list)
    page_texts: list[str] = field(default_factory=list)
    facts: CompanyExtraction | None = None
    claims: list[_PendingClaim] = field(default_factory=list)
    company_id: UUID | None = None
    score: CompanyScore | None = None
    roles: list[str] = field(default_factory=list)
    identity_status: Literal["provisional", "confirmed"] = "provisional"
    fetch_failures: list[_FetchFailure] = field(default_factory=list)
    attempted_urls: list[str] = field(default_factory=list)
    deferred: bool = False
    unprocessed_reason: str = ""
    content_quality: str | None = None
    extraction_outcome: str = ""


@dataclass
class _Workflow:
    product: ProductInput
    pack: IndustryPack
    run: ProviderRun
    sessions: SessionOpener
    now: datetime
    run_id: UUID
    queries: list[SearchQuery] = field(default_factory=list)
    cursor: int = 0
    sequence: int = 0
    source_classes: dict[str, str] = field(default_factory=dict)
    discovery_count: int = 0
    fetch_failure_count: int = 0
    iteration: int = 0
    new_domains: int = 0
    qualified_count: int = 0
    companies: list[_Company] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    discarded: list[str] = field(default_factory=list)
    executed_queries: list[str] = field(default_factory=list)
    attribute_ids: frozenset[str] = frozenset()
    stop_reason: str = ""
    status: str = "running"
    on_progress: Callable[[str, dict[str, int]], None] | None = None
    icp: IdealCustomerProfile | None = None
    plan: SearchPlan | None = None
    batch: list[SearchResult] = field(default_factory=list)
    candidates: list[SearchResult] = field(default_factory=list)
    batch_leads: list[str] = field(default_factory=list)
    iteration_feedback: list[dict[str, str]] = field(default_factory=list)
    fetch_blocked: bool = False

    async def interpret_product(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        self._report("planning")
        try:
            timeout = _bounded_timeout(self.run, self.run.request_policy.llm_timeout_seconds)
            source: Literal["fake_provider", "live_provider"] = (
                "live_provider" if self.run.mode == "live" else "fake_provider"
            )
            targeting = await generate_targeting(
                self.product,
                self.pack,
                _BudgetedLlm(self.run, timeout),
                timeout_seconds=timeout,
                analysis_source=source,
                model_name=self.run.model_name,
            )
        except ProviderError as exc:
            return self._fail(exc)
        attributes = [item.id for item in targeting.product_profile.attributes]
        if targeting.product_profile.category_id:
            attributes.append(targeting.product_profile.category_id)
        self.attribute_ids = frozenset(attributes)
        provenance = targeting.product_profile.provenance.model_dump()
        with self.sessions.transaction() as store:
            store.save_product_profile(
                run_id=self.run_id,
                attributes=attributes,
                use_cases=[item.description for item in targeting.product_profile.use_cases],
                target_industries=[targeting.product_profile.industry_id],
                commercial_requirements=list(self.product.characteristics),
                provenance=provenance,
            )
        self.icp = targeting.ideal_customer_profile
        self.plan = targeting.search_plan
        return {}

    async def build_icp(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        icp = self.icp
        if icp is None:
            return self._stop("provider_failure")
        with self.sessions.transaction() as store:
            store.save_icp(
                run_id=self.run_id,
                buyer_categories=list(icp.buyer_categories),
                geography={
                    "country": icp.geography.country,
                    "regions": ",".join(icp.geography.regions),
                },
                industries=[icp.industry_id],
                characteristics=list(icp.characteristics),
                keywords=list(icp.keywords),
                exclusion_criteria=list(icp.exclusion_criteria),
                provenance=icp.provenance.model_dump(),
            )
        return {}

    async def plan_queries(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        if self.plan is None:
            return self._stop("provider_failure")
        self.queries = list(self.plan.queries)
        self._checkpoint("plan_queries")
        return {}

    async def search(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        if self.cursor >= len(self.queries):
            self.stop_reason = "no_new_domains"
            return {"stop_reason": "no_new_domains"}
        self._report("searching")
        if self.run.remaining_seconds() <= 0:
            return self._stop("budget_exhausted")
        query = self.queries[self.cursor]
        self.cursor += 1
        self.iteration += 1
        self.new_domains = 0
        self.batch = []
        try:
            timeout = _bounded_timeout(self.run, self.run.request_policy.read_timeout_seconds)
            response = await self.run.search(_search_request(query.text, self.run, timeout))
        except ProviderError as exc:
            return self._fail(exc)
        self.executed_queries.append(query.text)
        with self.sessions.transaction() as store:
            query_id = store.add_search_query(
                run_id=self.run_id,
                iteration=self.iteration,
                query_text=query.text,
                intent=query.intent,
                rationale=query.rationale,
            )
            for result in response.results:
                source_class, reason = classify_source(result.title, result.snippet)
                self.source_classes[result.url] = source_class
                store.add_search_result(
                    query_id=query_id,
                    title=result.title,
                    url=result.url,
                    snippet=result.snippet,
                    rank=result.rank,
                    provider=result.provider,
                    retrieved_at=result.retrieved_at,
                    source_class=source_class,
                )
                if source_class in {"discovery_source", "contextual_source", "irrelevant_source"}:
                    self._record_discovery(store, result, source_class, reason)
        self.batch = list(response.results)
        self._checkpoint("search")
        return {}

    async def extract_candidates(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        results = self.batch
        document = "\n".join(f"{item.url}\n{item.snippet}" for item in results)
        returned = {item.url for item in results}
        try:
            timeout = _bounded_timeout(self.run, self.run.request_policy.llm_timeout_seconds)
            completion = await self.run.complete_structured(
                "extract_candidates",
                CandidateExtraction,
                [LlmMessage(role="user", content=json.dumps({"document": document}))],
                timeout,
            )
        except ProviderError as exc:
            return self._fail(exc)
        extraction = CandidateExtraction.model_validate(completion.payload)
        proposed = extraction.urls
        for url in proposed:
            if url not in returned:
                self._note(self.discarded, f"rejected url outside provider results: {url}")
        accepted = provider_urls(proposed, returned)
        by_url = {item.url: item for item in results}
        self.candidates = []
        for url in accepted:
            if self.run.accept_url(url) is None:
                self._note(self.discarded, f"rejected unsafe url: {url}")
                continue
            self.candidates.append(by_url[url])
        self._collect_leads(extraction.organization_names)
        self._apply_search_feedback()
        self._checkpoint("extract_candidates")
        return {}

    async def resolve_entities(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        known = {company.key: company for company in self.companies}
        limit = self.run.budget.limits.max_discovered_companies
        for result in self.candidates:
            source_class = self.source_classes.get(result.url, "unknown_source")
            if source_class in {"discovery_source", "contextual_source", "irrelevant_source"}:
                self._note(self.discarded, f"publisher is not a buyer candidate: {result.url}")
                continue
            domain = registrable_domain(host_of(result.url) or "")
            key = company_key(domain, "", result.url)
            company = known.get(key)
            if company is None:
                if len(self.companies) >= limit:
                    self._note(self.discarded, f"discovery limit skipped {result.url}")
                    continue
                company = _Company(
                    key=key,
                    domain=domain,
                    name=domain or "Unconfirmed organization",
                )
                self.companies.append(company)
                known[key] = company
                self.new_domains += 1
            if result.url not in company.urls:
                company.urls.append(result.url)
            company.snippets.append(result.snippet)
        return {}

    async def fetch_sources(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        self._report("researching")
        page_limit = self.run.budget.limits.max_pages_per_company
        ordered = sorted(
            self.companies,
            key=lambda company: _fetch_priority(company, self.source_classes),
            reverse=True,
        )
        for company in ordered:
            if self.fetch_blocked:
                break
            if company.score is not None:
                continue
            fetched = {page.url for page in company.pages}
            attempted = set(company.attempted_urls)
            remaining = [url for url in company.urls if url not in fetched and url not in attempted]
            distinct_urls = len(attempted)
            for url in remaining:
                if distinct_urls >= page_limit:
                    break
                if self.run.remaining_seconds() <= 0:
                    company.deferred = True
                    company.unprocessed_reason = (
                        "run deadline expired before this page was requested"
                    )
                    self.fetch_blocked = True
                    break
                high_priority = self.source_classes.get(url) == "potential_buyer_website"
                remaining_fetches = _fetch_units_remaining(self.run)
                attempt_limit = fetch_attempt_limit(
                    high_priority=high_priority,
                    remaining_fetches=remaining_fetches,
                    another_iteration=self._another_iteration_possible(),
                    policy_attempts=self.run.request_policy.max_attempts,
                )
                if attempt_limit <= 0:
                    company.deferred = True
                    if remaining_fetches <= 0:
                        company.unprocessed_reason = (
                            "fetch budget exhausted before this page was requested"
                        )
                        self.fetch_blocked = True
                    else:
                        company.unprocessed_reason = (
                            "fetch unit reserved for a later search iteration"
                        )
                    break
                company.deferred = False
                company.attempted_urls.append(url)
                distinct_urls += 1
                before = self.run.budget.attempted["fetch"]
                started = time.perf_counter()
                try:
                    response = await self.run.fetch(url, attempt_limit=attempt_limit)
                except ProviderError as exc:
                    consumed = self.run.budget.attempted["fetch"] - before
                    if exc.code == "budget_exhausted" and consumed == 0:
                        company.attempted_urls.pop()
                        company.deferred = True
                        company.unprocessed_reason = (
                            "fetch budget exhausted before this page was requested"
                        )
                        self.fetch_blocked = True
                        self._note(self.errors, exc.code)
                        break
                    if exc.code == "budget_exhausted":
                        self.fetch_blocked = True
                    self._record_fetch_failure(
                        company,
                        url,
                        exc,
                        attempt_count=max(1, consumed),
                        elapsed_ms=int((time.perf_counter() - started) * 1000),
                    )
                    self._note(self.errors, f"{exc.code}: {url}")
                    if self.fetch_blocked:
                        break
                    continue
                content = response.content
                quality = assess_content(content)
                company.content_quality = quality
                company.page_texts.append(content)
                company.pages.append(
                    _Page(
                        url=response.final_url,
                        excerpt=content[:500] or "page",
                        content_hash=hashlib.sha256(content.encode()).hexdigest(),
                        retrieved_at=response.retrieved_at,
                        http_status=response.http_status,
                        provider=response.provider,
                        content_quality=quality,
                    )
                )
        return {}

    async def extract_company(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        for company in self.companies:
            if company.facts is not None or not company.pages:
                continue
            if all(page.content_quality != "substantive" for page in company.pages):
                company.facts = CompanyExtraction()
                company.extraction_outcome = "skipped_unusable"
                company.page_texts.clear()
                continue
            merged = CompanyExtraction()
            company.extraction_outcome = "not_reached"
            live_pages: list[tuple[datetime, str]] = []
            for index, page_text in enumerate(company.page_texts):
                try:
                    timeout = _bounded_timeout(
                        self.run,
                        self.run.request_policy.llm_timeout_seconds,
                    )
                    completion = await self.run.complete_structured(
                        "extract_company",
                        CompanyExtraction,
                        [
                            LlmMessage(
                                role="user",
                                content=json.dumps({"document": page_text}),
                            )
                        ],
                        timeout,
                    )
                except ProviderError as exc:
                    return self._fail(exc)
                raw = CompanyExtraction.model_validate(completion.payload)
                if self.run.mode == "live":
                    parsed = verify_live_extraction(raw, page_text)
                    if index < len(company.pages):
                        live_pages.append((company.pages[index].retrieved_at, page_text))
                    support = supporting_text(parsed)
                    if support and index < len(company.pages):
                        company.pages[index].excerpt = support[:1000]
                else:
                    parsed = facts_are_supported(raw, page_text)
                merged = _merge_facts(merged, parsed)
            if self.run.mode == "live":
                merged = apply_cross_page_conflicts(
                    merged,
                    live_pages,
                    merged.canonical_name or company.name,
                )
            company.facts = merged
            company.extraction_outcome = "validated"
            company.page_texts.clear()
            if merged.canonical_name:
                company.name = merged.canonical_name
                company.identity_status = "confirmed"
        return {}

    async def verify_evidence(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        for company in self.companies:
            if company.score is not None or company.facts is None:
                continue
            facts = company.facts
            page_index = _page_index(company)
            if facts.us_presence == "verified":
                company.claims.append(
                    _PendingClaim("us_presence", "verified", "verified", page_index)
                )
            elif facts.us_presence == "contradicted":
                company.claims.append(
                    _PendingClaim("us_presence", "contradicted", "contradicted", page_index)
                )
            for attribute in facts.product_attributes:
                if attribute in self.attribute_ids:
                    company.claims.append(
                        _PendingClaim("product_relevance", attribute, "verified", page_index)
                    )
            for region in facts.regions:
                company.claims.append(
                    _PendingClaim("geographic_coverage", region, "verified", page_index)
                )
            for characteristic in facts.characteristics:
                if characteristic in self.product.characteristics:
                    company.claims.append(
                        _PendingClaim(
                            "business_description",
                            characteristic,
                            "verified",
                            page_index,
                        )
                    )
        return {}

    async def classify_roles(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        allowed = {role.id: role for role in self.pack.roles}
        for company in self.companies:
            if company.score is not None or company.facts is None:
                continue
            company.roles = []
            for role_id in company.facts.roles:
                if role_id not in allowed:
                    self._note(self.discarded, f"rejected unknown role {role_id}")
                    continue
                if role_id not in company.roles:
                    company.roles.append(role_id)
        return {}

    async def extract_signals(self, state: ResearchState) -> ResearchState:
        """Keep page signals. Live SAM.gov notices attach only when identity matches."""
        if state.get("stop_reason") or not self.run.procurement_enabled:
            return {}
        if self.executed_queries:
            query = self.executed_queries[0]
        else:
            query = self.product.product_description
        try:
            timeout = _bounded_timeout(self.run, self.run.request_policy.read_timeout_seconds)
            response = await self.run.search_opportunities(
                ProcurementRequest(
                    query=query[:300],
                    limit=min(5, self.run.budget.limits.max_results_per_query),
                    timeout_seconds=timeout,
                    run_id=self.run.run_id,
                )
            )
        except ProviderError as exc:
            if exc.code == "budget_exhausted":
                return self._fail(exc)
            self._note(self.errors, f"{exc.code}: procurement")
            return {}
        for notice in response.notices:
            company = _matching_company(self.companies, notice)
            if company is None:
                self._note(self.discarded, f"unmatched procurement notice {notice.notice_id}")
                continue
            _attach_notice(company, notice)
        return {}

    async def score_companies(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        self._report("scoring")
        roles = {role.id: role for role in self.pack.roles}
        for company in self.companies:
            if company.score is not None:
                continue
            if company.deferred and not company.pages and not company.attempted_urls:
                continue
            facts = company.facts or CompanyExtraction()
            scored = score_company(_score_input(company, facts, self, roles), self.pack)
            company.score = scored
            self._persist_company(company, facts, roles)
            if scored.qualification == "qualified":
                self.qualified_count += 1
        self._apply_evidence_feedback()
        return {}

    async def decide_iteration(self, state: ResearchState) -> ResearchState:
        if state.get("stop_reason"):
            return {}
        if self.fetch_blocked:
            return self._stop("budget_exhausted")
        if self.qualified_count >= self.run.budget.limits.target_qualified:
            return self._stop("target_met")
        if self.run.remaining_seconds() <= 0:
            return self._stop("budget_exhausted")
        if self.cursor >= len(self.queries):
            return self._stop("no_new_domains")
        if self.iteration >= self.run.budget.limits.max_iterations:
            return self._stop("iterations_exhausted")
        return {}

    async def persist_results(self, state: ResearchState) -> ResearchState:
        reason = state.get("stop_reason") or self.stop_reason or "no_new_domains"
        self.stop_reason = reason
        self._persist_unprocessed()
        status = _status(reason, _persisted_count(self.companies), len(self.errors))
        self._report("persisting")
        with self.sessions.transaction() as store:
            stored = store.finish_run(
                self.run_id,
                status=_status_literal(status),
                stop_reason=reason,
                error_code=_error_code(reason, self.errors),
                usage=self._usage_snapshot(),
            )
        self.status = stored.status
        self._checkpoint("persist_results")
        return {"stop_reason": stored.stop_reason or reason}

    def _persist_company(
        self,
        company: _Company,
        facts: CompanyExtraction,
        roles: dict[str, BuyerRole],
    ) -> None:
        presence = _stored_presence(facts.us_presence)
        with self.sessions.transaction() as store:
            if company.company_id is None and company.domain:
                existing = store.find_company_by_domain(company.domain)
                if existing is not None:
                    company.company_id = existing.id
            if company.company_id is None:
                created = store.create_company(
                    NewCompany(
                        canonical_name=company.name or company.domain or "Unknown company",
                        canonical_domain=company.domain,
                        alternative_domains=_alternative_domains(company),
                        website_url=company.urls[0] if company.urls else None,
                        us_presence=presence,
                        geographies=list(facts.regions),
                        products_and_services=list(facts.product_attributes),
                    )
                )
                company.company_id = created.id
            assert company.company_id is not None
            for page in company.pages:
                evidence = store.add_evidence(
                    _page_evidence(company, page, self.run_id, self.pack.freshness_policy.id)
                )
                page.evidence_id = evidence.id
            snippet_evidence = None
            if company.snippets:
                snippet_evidence = store.add_evidence(
                    _snippet_evidence(
                        company,
                        self.run_id,
                        self.now,
                        self.pack.freshness_policy.id,
                        "tavily" if self.run.mode == "live" else "fake_search",
                    )
                )
            page_ids = [page.evidence_id for page in company.pages if page.evidence_id]
            provenance = _claim_provenance(self.run.mode, self.run.model_name)
            for claim in company.claims:
                evidence_ids: list[UUID] = []
                if claim.page_index is not None and claim.status == "verified":
                    evidence_ids = page_ids[:1]
                elif claim.page_index is not None:
                    evidence_ids = page_ids[:1]
                elif snippet_evidence is not None and claim.status != "verified":
                    evidence_ids = [snippet_evidence.id]
                if claim.status == "verified" and not evidence_ids:
                    continue
                store.add_claim(
                    NewClaim(
                        company_id=company.company_id,
                        run_id=self.run_id,
                        claim_type=claim.claim_type,
                        value=claim.value,
                        status=claim.status,
                        evidence_ids=evidence_ids,
                        provenance=provenance,
                    )
                )
            role_drafts: list[NewCompanyRole] = []
            for role_id in company.roles:
                role = roles.get(role_id)
                if role is None or not page_ids:
                    continue
                role_drafts.append(
                    NewCompanyRole(
                        company_id=company.company_id,
                        run_id=self.run_id,
                        role=role_id,
                        status="verified",
                        evidence_ids=page_ids[:1],
                        provenance=provenance,
                    )
                )
            if role_drafts:
                store.add_roles(role_drafts)
            if page_ids:
                for signal in facts.signals:
                    store.add_buying_signal(
                        NewBuyingSignal(
                            company_id=company.company_id,
                            run_id=self.run_id,
                            signal_type=signal.signal_type,
                            directness=signal.directness,
                            strength=_strength(signal.directness),
                            source_date=(
                                date.fromisoformat(signal.source_date)
                                if signal.source_date
                                else None
                            ),
                            evidence_id=page_ids[0],
                            summary=signal.summary,
                        )
                    )
            assert company.score is not None
            store.save_run_company(
                NewRunCompany(
                    run_id=self.run_id,
                    company_id=company.company_id,
                    qualification=company.score.qualification,
                    score_earned=company.score.earned,
                    score_applicable=company.score.applicable,
                    component_scores=company.score.components,
                    explanation=company.score.explanation[:4000],
                    product_relevance_summary=(
                        f"product_relevance={company.score.components['product_relevance']}"
                    ),
                    identity_status=company.identity_status,
                    processing_status="scored",
                    content_quality=company.content_quality,
                    extraction_outcome=company.extraction_outcome or "not_reached",
                )
            )
            for failure in company.fetch_failures:
                store.add_fetch_attempt(
                    run_id=self.run_id,
                    company_id=company.company_id,
                    url=failure.url,
                    error_category=failure.error_category,
                    http_status=failure.http_status,
                    robots_outcome=failure.robots_outcome,
                    redirect_outcome=failure.redirect_outcome,
                    attempt_count=failure.attempt_count,
                    elapsed_ms=failure.elapsed_ms,
                    retryable=failure.retryable,
                )

    def _persist_unprocessed(self) -> None:
        """Store discovered candidates that never received a score.

        The row keeps the provider URL and any page that was actually fetched.
        It does not invent a score, a claim, or a qualification.
        """
        for company in self.companies:
            if company.company_id is not None or company.score is not None:
                continue
            if not company.urls and not company.domain:
                continue
            reason = (
                company.unprocessed_reason
                or "Discovered from a provider URL and not scored before the run stopped."
            )
            with self.sessions.transaction() as store:
                created = store.create_company(
                    NewCompany(
                        canonical_name=company.name or company.domain or "Unconfirmed organization",
                        canonical_domain=company.domain,
                        website_url=company.urls[0] if company.urls else None,
                    )
                )
                company.company_id = created.id
                for page in company.pages:
                    evidence = store.add_evidence(
                        _page_evidence(company, page, self.run_id, self.pack.freshness_policy.id)
                    )
                    page.evidence_id = evidence.id
                store.save_run_company(
                    NewRunCompany(
                        run_id=self.run_id,
                        company_id=created.id,
                        qualification="unprocessed",
                        score_earned=None,
                        score_applicable=None,
                        component_scores={},
                        explanation=reason[:4000],
                        product_relevance_summary="",
                        identity_status="provisional",
                        processing_status="unprocessed",
                        content_quality=company.content_quality,
                        extraction_outcome=company.extraction_outcome or "not_reached",
                    )
                )

    def _another_iteration_possible(self) -> bool:
        if self.iteration >= self.run.budget.limits.max_iterations:
            return False
        return self.cursor < len(self.queries)

    def _fail(self, exc: ProviderError) -> ResearchState:
        self._note(self.errors, exc.code)
        reason = "budget_exhausted" if exc.code == "budget_exhausted" else "provider_failure"
        return self._stop(reason)

    def _stop(self, reason: str) -> ResearchState:
        self.stop_reason = reason
        return {"stop_reason": reason}

    def _note(self, sink: list[str], message: str) -> None:
        if len(sink) < 20:
            sink.append(message[:300])

    def _usage_snapshot(self) -> dict[str, int]:
        usage = {key: int(value) for key, value in self.run.budget.attempted.items()}
        usage["queries_executed"] = len(self.executed_queries)
        usage["companies_discovered"] = len(self.companies)
        usage["companies_researched"] = sum(
            1 for company in self.companies if company.score is not None
        )
        usage["unprocessed_companies"] = sum(
            1
            for company in self.companies
            if company.score is None and company.company_id is not None
        )
        usage["qualified_companies"] = self.qualified_count
        for operation, count in self.run.budget.failed.items():
            if count:
                usage[f"{operation}_failed"] = count
        if self.run.tokens_known:
            usage["llm_input_tokens"] = self.run.input_tokens
            usage["llm_output_tokens"] = self.run.output_tokens
        if "search" in self.run.reported_units:
            usage["search_reported_credits"] = self.run.reported_units["search"]
        if "fetch" in self.run.reported_units:
            usage["fetch_reported_credits"] = self.run.reported_units["fetch"]
        usage["discovery_records"] = self.discovery_count
        usage["fetch_failures"] = self.fetch_failure_count
        usage["provisional_companies"] = sum(
            1 for company in self.companies if company.identity_status == "provisional"
        )
        return usage

    def _record_discovery(
        self,
        store: ResearchStore,
        result: SearchResult,
        source_class: str,
        reason: str,
    ) -> None:
        leads = extract_leads(result.title, result.snippet)
        domain = registrable_domain(host_of(result.url) or "") or ""
        note = reason if not leads else f"{reason}; lead: {leads[0]}"
        store.add_discovery_record(
            run_id=self.run_id,
            source_url=result.url,
            publisher_domain=domain or "unknown",
            source_class=source_class,
            title=result.title,
            lead_name=leads[0] if leads else None,
            outcome="unresolved" if leads else "rejected",
            note=note,
        )
        self.discovery_count += 1

    def _collect_leads(self, proposed: list[str]) -> None:
        """Keep organization names the source text supports. Drop invented names."""
        leads: list[str] = []
        for result in self.batch:
            local = extract_leads(result.title, result.snippet)
            chosen = accept_organization_names(proposed, f"{result.title}\n{result.snippet}")
            names = chosen or local
            for name in names:
                if name not in leads:
                    leads.append(name)
            with self.sessions.transaction() as store:
                if result.url in self.source_classes and self.source_classes[result.url] in {
                    "discovery_source",
                    "contextual_source",
                    "irrelevant_source",
                }:
                    store.set_discovery_lead(
                        run_id=self.run_id,
                        source_url=result.url,
                        lead_name=names[0] if names else None,
                        outcome="unresolved" if names else "rejected",
                        note=_lead_note(
                            names,
                            name_normalization_notes(result.title, result.snippet),
                        ),
                    )
        for name in proposed:
            if not accept_organization_names([name], _batch_text(self.batch)):
                self._note(self.discarded, f"rejected unsupported organization: {name[:80]}")
        self.batch_leads = leads

    def _apply_search_feedback(self) -> None:
        """Choose the next query from this batch. This does not call the model again."""
        classes = [self.source_classes.get(item.url, "unknown_source") for item in self.batch]
        buyer_found = any(item in {"potential_buyer_website", "unknown_source"} for item in classes)
        if self.batch_leads and not buyer_found:
            lead = self.batch_leads[0]
            self._insert_lead(lead)
            reason = (
                f"Named organization {lead} is supported by the discovery text "
                "and has no resolved website."
            )
            self._remember_feedback("named_lead", reason)
            return
        if classes and all(item == "contextual_source" for item in classes):
            reason = (
                "First results were contextual market reports without a supported "
                "organization, so the next query uses another commercial intent."
            )
            self._promote(
                ("dealer_network", "wholesale_catalog", "private_label", "supplier_partnership"),
                reason,
            )
            self._remember_feedback("contextual_only", reason)
            return
        if classes and all(item == "discovery_source" for item in classes):
            reason = (
                "First results were discovery directories without a supported "
                "organization, so the next query seeks a commercial page."
            )
            self._promote(_COMMERCIAL_INTENTS, reason)
            self._remember_feedback("discovery_directories", reason)
            return
        self._skip_executed()
        self._remember_feedback(
            "candidates_or_mixed",
            "The next planned commercial query remains because the batch included "
            "a possible organization website.",
        )

    def _apply_evidence_feedback(self) -> None:
        """Adjust the following query after fetch and scoring, still without a model call."""
        next_query = self.queries[self.cursor] if self.cursor < len(self.queries) else None
        if next_query is not None and next_query.intent == "lead_resolution":
            return
        if (
            self.companies
            and all(not company.pages for company in self.companies)
            and any(company.fetch_failures for company in self.companies)
        ):
            reason = (
                "Discovered candidate pages were not retrieved, so the next query "
                "changes commercial intent instead of repeating the failed page."
            )
            self._promote(
                ("supplier_partnership", "dealer_network", "wholesale_catalog"),
                reason,
            )
            self._remember_feedback("fetches_failed", reason)
            return
        weak = [
            company
            for company in self.companies
            if company.pages and company.score and company.score.qualification != "qualified"
        ]
        if not weak:
            return
        gates = [gate for company in weak if company.score for gate in company.score.failed_gates]
        intents: tuple[str, ...]
        if any("buyer role" in gate for gate in gates):
            observation = "insufficient_buyer_role"
            reason = (
                "Qualification evidence lacks a verified buyer role, so the next "
                "query uses a commercial role intent."
            )
            intents = ("dealer_network", "role_search", "wholesale_catalog")
        elif any("U.S. market presence" in gate for gate in gates):
            observation = "insufficient_us_presence"
            reason = (
                "Qualification evidence lacks verified U.S. commercial presence, "
                "so the next query keeps a United States commercial intent."
            )
            intents = ("purchasing_organization", "dealer_network", "wholesale_catalog")
        elif any("product relevance" in gate for gate in gates):
            observation = "insufficient_product_relevance"
            reason = (
                "Qualification evidence lacks verified product relevance, so the "
                "next query seeks a commercial catalog."
            )
            intents = ("wholesale_catalog", "private_label", "official_company")
        else:
            observation = "insufficient_qualification"
            reason = (
                "Qualification evidence is below the threshold, so the next query "
                "uses a different commercial intent."
            )
            intents = _COMMERCIAL_INTENTS
        self._promote(intents, reason)
        self._remember_feedback(observation, reason)

    def _insert_lead(self, lead: str) -> None:
        text = f"{lead} official website"[:300]
        folded = normalize_query(text)
        executed = {normalize_query(item) for item in self.executed_queries}
        if folded in executed or any(normalize_query(item.text) == folded for item in self.queries):
            return
        remaining = self.run.budget.limits.max_search_queries - self.run.budget.attempted["search"]
        if remaining <= 0 or self.cursor >= self.run.budget.limits.max_iterations:
            return
        self.queries.insert(
            self.cursor,
            SearchQuery(
                text=text,
                purpose="buyer_discovery",
                intent="lead_resolution",
                rationale=f"Named in a discovery source: {lead}"[:300],
            ),
        )

    def _promote(self, intents: tuple[str, ...], reason: str) -> None:
        """Move one not-yet-run commercial query to the cursor and record why."""
        self._skip_executed()
        last = self.queries[self.cursor - 1].intent if 0 < self.cursor <= len(self.queries) else ""
        wanted = tuple(item for item in intents if item != last) or intents
        executed = {normalize_query(item) for item in self.executed_queries}
        for intent in wanted:
            for index in range(self.cursor, len(self.queries)):
                query = self.queries[index]
                if query.intent != intent or normalize_query(query.text) in executed:
                    continue
                chosen = self.queries.pop(index).model_copy(update={"rationale": reason[:300]})
                self.queries.insert(self.cursor, chosen)
                return
        if self.cursor < len(self.queries):
            current = self.queries[self.cursor]
            self.queries[self.cursor] = current.model_copy(update={"rationale": reason[:300]})

    def _remember_feedback(self, observation: str, reason: str) -> None:
        self._skip_executed()
        nxt = self.queries[self.cursor] if self.cursor < len(self.queries) else None
        search_limit = self.run.budget.limits.max_search_queries
        llm_limit = self.run.budget.limits.max_llm_calls
        self.iteration_feedback.append(
            {
                "observation": observation,
                "next_intent": nxt.intent if nxt else "",
                "reason": (nxt.rationale if nxt else reason)[:300],
                "search_remaining": str(max(0, search_limit - self.run.budget.attempted["search"])),
                "fetch_remaining": str(_fetch_units_remaining(self.run)),
                "llm_remaining": str(max(0, llm_limit - self.run.budget.attempted["llm"])),
            }
        )

    def _skip_executed(self) -> None:
        executed = {normalize_query(text) for text in self.executed_queries}
        while self.cursor < len(self.queries):
            if normalize_query(self.queries[self.cursor].text) not in executed:
                break
            self.cursor += 1

    def _record_fetch_failure(
        self,
        company: _Company,
        url: str,
        exc: ProviderError,
        *,
        attempt_count: int,
        elapsed_ms: int,
    ) -> None:
        diagnostic = diagnose_fetch_failure(exc)
        self.fetch_failure_count += 1
        company.fetch_failures.append(
            _FetchFailure(
                url=url,
                error_category=diagnostic.error_category,
                http_status=diagnostic.http_status,
                robots_outcome=diagnostic.robots_outcome,
                redirect_outcome=diagnostic.redirect_outcome,
                attempt_count=attempt_count,
                elapsed_ms=max(0, elapsed_ms),
                retryable=diagnostic.retryable,
            )
        )

    def _checkpoint(self, node_name: str) -> None:
        self.sequence += 1
        latest = self.iteration_feedback[-1] if self.iteration_feedback else {}
        state = {
            "iteration": str(self.iteration),
            "queries": str(len(self.executed_queries)),
            "companies": str(len(self.companies)),
            "discoveries": str(self.discovery_count),
            "search_remaining": str(
                max(
                    0,
                    self.run.budget.limits.max_search_queries - self.run.budget.attempted["search"],
                )
            ),
            "fetch_remaining": str(_fetch_units_remaining(self.run)),
            "llm_remaining": str(
                max(0, self.run.budget.limits.max_llm_calls - self.run.budget.attempted["llm"])
            ),
            "feedback": latest.get("next_intent", ""),
            "feedback_observation": latest.get("observation", ""),
            "unprocessed": str(sum(1 for company in self.companies if company.score is None)),
        }
        with self.sessions.transaction() as store:
            store.add_checkpoint(
                run_id=self.run_id,
                node_name=node_name,
                sequence=self.sequence,
                state=state,
            )

    def _report(self, stage: str) -> None:
        if self.on_progress is None:
            return
        self.on_progress(stage, self._usage_snapshot())


class _BudgetedLlm:
    """Routes targeting calls through the open run so they cannot skip the ledger."""

    def __init__(self, run: ProviderRun, timeout: float) -> None:
        self._run = run
        self._timeout = timeout

    async def complete_structured(
        self,
        task: str,
        schema: type[BaseModel],
        messages: list[LlmMessage],
        timeout: float,
    ) -> StructuredCompletion:
        return await self._run.complete_structured(
            task,
            schema,
            messages,
            min(timeout, self._timeout),
        )


class DatabaseSessions:
    """Adapts the Phase 4 session factory to short workflow transactions."""

    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    @contextmanager
    def transaction(self) -> Iterator[ResearchStore]:
        with open_transaction(self._factory) as store:
            yield store


async def run_research(
    *,
    product: ProductInput,
    pack: IndustryPack,
    run: ProviderRun,
    sessions: SessionOpener,
    now: datetime,
    existing_run_id: UUID | None = None,
    on_progress: Callable[[str, dict[str, int]], None] | None = None,
) -> ResearchOutcome:
    """Execute the documented graph once. The caller supplies the open ProviderRun."""
    if existing_run_id is None:
        with sessions.transaction() as store:
            created = store.create_run(
                NewResearchRun(
                    industry_id=pack.id,
                    industry_pack_version=pack.version,
                    industry_pack_hash=pack.content_hash,
                    status="running",
                    provider_mode=_stored_mode(run.mode),
                    input_payload={
                        "industry_id": product.industry_id,
                        "product_description": product.product_description[:500],
                        "buyer_categories": ",".join(product.buyer_categories),
                    },
                    budgets={
                        key: value
                        for key, value in run.budget.limits.model_dump().items()
                        if isinstance(value, int)
                    },
                )
            )
        run_id = created.id
    else:
        with sessions.transaction() as store:
            marked = store.mark_running(existing_run_id)
        if marked.status != "running":
            return ResearchOutcome(
                run_id=existing_run_id,
                status=marked.status,
                stop_reason=marked.stop_reason or "",
                iteration=0,
                companies=[],
                qualified=[],
                errors=[],
                discarded=[],
                executed_queries=[],
            )
        run_id = existing_run_id
    workflow = _Workflow(
        product=product,
        pack=pack,
        run=run,
        sessions=sessions,
        now=now,
        run_id=run_id,
        on_progress=on_progress,
    )
    graph = _compile(workflow)
    try:
        await graph.ainvoke({}, config={"recursion_limit": 80})
    except asyncio.CancelledError:
        _finish_interrupted(workflow, sessions, run, cancelled=True)
        raise
    except Exception as exc:
        cancelled = _is_cancelled(exc)
        _finish_interrupted(workflow, sessions, run, cancelled=cancelled)
        if cancelled:
            raise asyncio.CancelledError from exc
        raise
    return _outcome(workflow)


_ROUTES: dict[Hashable, str] = {"search": "search", "persist_results": "persist_results"}


def _compile(workflow: _Workflow) -> CompiledStateGraph[ResearchState]:
    """One state machine. Conditional edges stop the search loop."""
    builder: StateGraph[ResearchState] = StateGraph(ResearchState)
    builder.add_node("interpret_product", workflow.interpret_product)
    builder.add_node("build_icp", workflow.build_icp)
    builder.add_node("plan_queries", workflow.plan_queries)
    builder.add_node("search", workflow.search)
    builder.add_node("extract_candidates", workflow.extract_candidates)
    builder.add_node("resolve_entities", workflow.resolve_entities)
    builder.add_node("fetch_sources", workflow.fetch_sources)
    builder.add_node("extract_company", workflow.extract_company)
    builder.add_node("verify_evidence", workflow.verify_evidence)
    builder.add_node("classify_roles", workflow.classify_roles)
    builder.add_node("extract_signals", workflow.extract_signals)
    builder.add_node("score_companies", workflow.score_companies)
    builder.add_node("decide_iteration", workflow.decide_iteration)
    builder.add_node("persist_results", workflow.persist_results)
    builder.add_edge(START, "interpret_product")
    builder.add_edge("interpret_product", "build_icp")
    builder.add_edge("build_icp", "plan_queries")
    builder.add_conditional_edges("plan_queries", _route, _ROUTES)
    builder.add_edge("search", "extract_candidates")
    builder.add_edge("extract_candidates", "resolve_entities")
    builder.add_edge("resolve_entities", "fetch_sources")
    builder.add_edge("fetch_sources", "extract_company")
    builder.add_edge("extract_company", "verify_evidence")
    builder.add_edge("verify_evidence", "classify_roles")
    builder.add_edge("classify_roles", "extract_signals")
    builder.add_edge("extract_signals", "score_companies")
    builder.add_edge("score_companies", "decide_iteration")
    builder.add_conditional_edges("decide_iteration", _route, _ROUTES)
    builder.add_edge("persist_results", END)
    return builder.compile()


def _route(state: ResearchState) -> str:
    if state.get("stop_reason"):
        return "persist_results"
    return "search"


def _outcome(workflow: _Workflow) -> ResearchOutcome:
    ranked = [
        RankedCompany(
            company_id=company.company_id,
            domain=company.domain,
            name=company.name,
            qualification=company.score.qualification if company.score else "unqualified",
            earned=company.score.earned if company.score else 0,
            applicable=company.score.applicable if company.score else 0,
            components=dict(company.score.components) if company.score else {},
            roles=list(company.roles),
        )
        for company in workflow.companies
        if company.company_id is not None and company.score is not None
    ]
    qualified = [item for item in ranked if item.qualification == "qualified"]
    ordered = rank_companies(
        qualified,
        earned=lambda item: item.earned,
        applicable=lambda item: item.applicable,
        domain=lambda item: item.domain,
        company_id=lambda item: str(item.company_id),
    )
    return ResearchOutcome(
        run_id=workflow.run_id,
        status=workflow.status,
        stop_reason=workflow.stop_reason,
        iteration=workflow.iteration,
        companies=ordered + [item for item in ranked if item.qualification != "qualified"],
        qualified=ordered,
        errors=list(workflow.errors),
        discarded=list(workflow.discarded),
        executed_queries=list(workflow.executed_queries),
        iteration_feedback=list(workflow.iteration_feedback),
    )


def _lead_note(names: list[str], notes: list[str] | None = None) -> str:
    if not names:
        return "No supported organization name."
    extra = ""
    if len(names) > 1:
        extra = "; also named: " + ", ".join(names[1:3])
    text = f"Supported organization: {names[0]}{extra}"
    if notes:
        text = f"{text}. {notes[0]}"
    return text[:300]


def _batch_text(results: list[SearchResult]) -> str:
    return "\n".join(f"{item.title}\n{item.snippet}" for item in results)


def _bounded_timeout(run: ProviderRun, ceiling: float) -> float:
    remaining = run.remaining_seconds()
    if remaining <= 0:
        message = "run deadline exceeded"
        raise ProviderError(message, code="budget_exhausted")
    return min(ceiling, remaining)


def _search_request(query: str, run: ProviderRun, timeout: float) -> SearchRequest:
    return SearchRequest(
        query=query,
        limit=run.request_policy.max_results_per_query,
        timeout_seconds=timeout,
        run_id=run.run_id,
    )


def _merge_facts(left: CompanyExtraction, right: CompanyExtraction) -> CompanyExtraction:
    pair = {left.us_presence, right.us_presence}
    presence: Presence
    if "contradicted" in pair or pair == {"verified", "not_found"}:
        presence = "contradicted"
    elif left.us_presence == "missing":
        presence = right.us_presence
    else:
        presence = left.us_presence
    return CompanyExtraction(
        canonical_name=right.canonical_name or left.canonical_name,
        roles=_unique(left.roles + right.roles),
        us_presence=presence,
        regions=_unique(left.regions + right.regions),
        product_attributes=_unique(left.product_attributes + right.product_attributes),
        characteristics=_unique(left.characteristics + right.characteristics),
        signals=left.signals + right.signals,
    )


def _unique(values: list[str]) -> list[str]:
    seen: list[str] = []
    for value in values:
        if value not in seen:
            seen.append(value)
    return seen


def _page_index(company: _Company) -> int | None:
    return 0 if company.pages else None


def _score_input(
    company: _Company,
    facts: CompanyExtraction,
    workflow: _Workflow,
    roles: dict[str, BuyerRole],
) -> CompanyScoreInput:
    evidence = [
        ScoreEvidence(
            source_type=page.source_type,
            registrable_domain=company.domain or "",
            content_hash=page.content_hash,
            retrieved_at_present=True,
            content_quality=page.content_quality,
        )
        for page in company.pages
    ]
    if company.snippets:
        evidence.append(
            ScoreEvidence(
                source_type="search_snippet",
                registrable_domain=company.domain or "",
                content_hash=None,
                retrieved_at_present=True,
            )
        )
    claims = [
        ScoreClaim(
            claim_type=claim.claim_type,
            value=claim.value,
            status=claim.status,
            evidence_indexes=(0,) if claim.page_index is not None and evidence else (),
        )
        for claim in company.claims
    ]
    return CompanyScoreInput(
        product_attribute_ids=workflow.attribute_ids,
        requested_regions=frozenset(workflow.product.geography.regions),
        evidenced_regions=frozenset(facts.regions),
        us_presence=None if facts.us_presence == "missing" else facts.us_presence,
        requested_characteristics=tuple(workflow.product.characteristics),
        matched_characteristics=frozenset(
            item for item in facts.characteristics if item in workflow.product.characteristics
        ),
        roles=tuple(
            ScoreRole(
                role_id=role_id,
                status="verified",
                buyer_compatible=roles[role_id].buyer_compatible,
            )
            for role_id in company.roles
            if role_id in roles
        ),
        signals=tuple(ScoreSignal(directness=item.directness) for item in facts.signals),
        claims=tuple(claims),
        evidence=tuple(evidence),
        company_domain=company.domain,
    )


def _page_evidence(company: _Company, page: _Page, run_id: UUID, freshness: str) -> NewEvidence:
    host = host_of(page.url) or ""
    domain = registrable_domain(host) or company.domain or host
    return NewEvidence(
        company_id=_required_id(company),
        run_id=run_id,
        url=page.url,
        registrable_domain=domain,
        source_type=page.source_type,
        retrieved_at=page.retrieved_at,
        expires_at=None,
        freshness_policy=freshness,
        content_hash=page.content_hash,
        excerpt=page.excerpt or "page",
        http_status=page.http_status,
        provider=page.provider,
        byte_length=len(page.excerpt.encode()),
        content_quality=_stored_content_quality(page.content_quality),
    )


def _snippet_evidence(
    company: _Company,
    run_id: UUID,
    now: datetime,
    freshness: str,
    provider: str,
) -> NewEvidence:
    url = company.urls[0]
    host = host_of(url) or ""
    domain = registrable_domain(host) or company.domain or host
    return NewEvidence(
        company_id=_required_id(company),
        run_id=run_id,
        url=url,
        registrable_domain=domain,
        source_type="search_snippet",
        retrieved_at=now,
        expires_at=None,
        freshness_policy=freshness,
        excerpt=company.snippets[0][:1000],
        provider=provider,
    )


def _alternative_domains(company: _Company) -> list[str]:
    hosts: list[str] = []
    for url in company.urls:
        host = host_of(url)
        if host and host != company.domain and host not in hosts:
            hosts.append(host)
    return hosts


def _claim_provenance(mode: str, model_name: str | None) -> ProvenanceRecord:
    if mode == "live":
        return ProvenanceRecord(
            extractor_kind="llm",
            name="anthropic",
            version="1",
            model=model_name,
            prompt_version="phase8-v1",
            schema_version="1",
        )
    return ProvenanceRecord(
        extractor_kind="llm",
        name="fake_llm",
        version="1",
        schema_version="1",
    )


def _stored_mode(mode: str) -> Literal["fake", "demo", "live"]:
    if mode == "demo":
        return "demo"
    if mode == "live":
        return "live"
    return "fake"


def _matching_company(companies: list[_Company], notice: ProcurementNotice) -> _Company | None:
    awardee = notice.source_metadata.get("awardee", "")
    haystack = f"{notice.title}\n{notice.excerpt}\n{notice.url}\n{awardee}".casefold()
    for company in companies:
        if company.domain and company.domain.casefold() in haystack:
            return company
        folded = normalized_name(company.name)
        if len(folded) >= 8 and folded in haystack:
            return company
    return None


def _attach_notice(company: _Company, notice: ProcurementNotice) -> None:
    company.pages.append(
        _Page(
            url=notice.url,
            excerpt=notice.excerpt[:1000],
            content_hash=hashlib.sha256(notice.excerpt.encode()).hexdigest(),
            retrieved_at=notice.retrieved_at,
            http_status=200,
            provider=notice.provider,
            source_type="procurement_notice",
        )
    )
    if notice.posted_at is None:
        return
    if company.facts is None:
        company.facts = CompanyExtraction()
    open_now = notice.source_metadata.get("currently_open") == "true"
    summary = notice.excerpt if open_now else f"Not currently open. {notice.excerpt}"
    company.facts.signals.append(
        SignalFact(
            directness="direct" if open_now else "indirect",
            signal_type="procurement_opportunity",
            source_date=notice.posted_at.isoformat(),
            summary=summary[:1000],
        )
    )


def _strength(directness: str) -> Literal["low", "medium", "high"]:
    if directness == "direct":
        return "high"
    if directness == "indirect":
        return "medium"
    return "low"


def _persisted_count(companies: list[_Company]) -> int:
    return sum(1 for company in companies if company.company_id is not None)


def fetch_attempt_limit(
    *,
    high_priority: bool,
    remaining_fetches: int,
    another_iteration: bool,
    policy_attempts: int,
) -> int:
    """Return how many attempts this page may start, or zero to defer it.

    When another useful search iteration remains and more than one fetch unit
    is left, one unit stays reserved. A lower-priority page does not start a
    retry in that case. The count never exceeds the units this page can spend.
    A started attempt is not refunded by this function.
    """
    if remaining_fetches <= 0 or policy_attempts <= 0:
        return 0
    reserve = 1 if another_iteration and remaining_fetches > 1 else 0
    spendable = remaining_fetches - reserve
    if spendable <= 0:
        return 0
    if not high_priority and another_iteration:
        return 1
    return min(policy_attempts, spendable)


def _fetch_units_remaining(run: ProviderRun) -> int:
    limit = run.budget.limits.operation_limit("fetch")
    used = run.budget.attempted["fetch"] + run.budget.reserved["fetch"]
    return max(0, limit - used)


def _fetch_priority(company: _Company, classes: dict[str, str]) -> int:
    if any(classes.get(url) == "potential_buyer_website" for url in company.urls):
        return 2
    return 1


def _stored_content_quality(
    value: str,
) -> Literal["substantive", "boilerplate", "insufficient", "unassessed"]:
    if value in {"substantive", "boilerplate", "insufficient", "unassessed"}:
        return value  # type: ignore[return-value]
    return "unassessed"


def _status(
    reason: str, persisted: int, errors: int = 0
) -> Literal[
    "completed",
    "completed_partial",
    "failed",
    "cancelled",
]:
    if reason == "cancelled":
        return "cancelled"
    if reason in {"provider_failure", "budget_exhausted"}:
        return "completed_partial" if persisted else "failed"
    if reason == "iterations_exhausted" and errors:
        return "completed_partial"
    return "completed"


def _status_literal(
    status: str,
) -> Literal["completed", "completed_partial", "failed", "cancelled"]:
    if status == "completed":
        return "completed"
    if status == "completed_partial":
        return "completed_partial"
    if status == "cancelled":
        return "cancelled"
    return "failed"


def _error_code(reason: str, errors: list[str]) -> str | None:
    if reason == "provider_failure" and errors:
        return errors[-1][:80]
    if reason == "cancelled":
        return "cancelled"
    return None


def _stored_presence(value: str) -> UsPresence | None:
    if value == "verified":
        return "verified"
    if value == "not_found":
        return "not_found"
    if value == "contradicted":
        return "contradicted"
    return None


def _is_cancelled(exc: BaseException) -> bool:
    current: BaseException | None = exc
    while current is not None:
        if isinstance(current, asyncio.CancelledError):
            return True
        current = current.__cause__ or current.__context__
    return False


def _finish_interrupted(
    workflow: _Workflow,
    sessions: SessionOpener,
    run: ProviderRun,
    *,
    cancelled: bool,
) -> None:
    """Settle a run that is still nonterminal in the database."""
    runnable = False
    with sessions.transaction() as store:
        current = store.get_run(workflow.run_id)
        if current is None or current.status in {
            "completed",
            "completed_partial",
            "failed",
            "cancelled",
        }:
            if current is not None:
                workflow.status = current.status
                workflow.stop_reason = current.stop_reason or workflow.stop_reason
            return
        runnable = True
    if not runnable:
        return
    workflow.stop_reason = "cancelled" if cancelled else workflow.stop_reason or "provider_failure"
    workflow.status = "cancelled" if cancelled else "failed"
    usage = dict(run.budget.attempted)
    if cancelled:
        workflow._persist_unprocessed()
        usage = workflow._usage_snapshot()
    with sessions.transaction() as store:
        store.finish_run(
            workflow.run_id,
            status="cancelled" if cancelled else "failed",
            stop_reason=workflow.stop_reason,
            error_code="cancelled" if cancelled else "workflow_error",
            usage=usage,
        )


def _required_id(company: _Company) -> UUID:
    if company.company_id is None:
        message = "company id is missing"
        raise RuntimeError(message)
    return company.company_id
