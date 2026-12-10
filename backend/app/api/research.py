"""Research run routes. Creating a run returns before the workflow finishes."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.api.csv_export import CsvCompany, render_csv
from app.api.jobs import ResearchJobs
from app.core.config import Settings
from app.domain.contracts import (
    IDENTIFIER,
    GeographicConstraint,
    IndustryPack,
    ProductInput,
)
from app.persistence.records import NewResearchRun, ResearchRunRecord
from app.persistence.store import ResearchStore, transaction
from app.providers.budget import BudgetLimits
from app.providers.registry import ProviderRegistry
from app.workflow.research import DatabaseSessions, run_research
from app.workflow.scoring import rank_companies

logger = logging.getLogger("buyerscout.research")
router = APIRouter()
FIXTURE_NOTICE = (
    "provider_mode is fake. Live discovery is off and the offline demonstration "
    "catalog is not loaded. Companies in this response are not real buyers."
)
DEMO_FIXTURE_NOTICE = (
    "provider_mode is demo. This shortlist is the offline demonstration catalog. "
    "These companies are checked-in fixtures and are not real buyers."
)
LIVE_NOTICE = (
    "provider_mode is live. Companies and evidence in this run came from provider "
    "results. An empty qualified shortlist is a valid result."
)
ProviderModeName = Literal["fake", "demo", "live"]
_TERMINAL = {"completed", "completed_partial", "failed", "cancelled"}
_EXPORTABLE = {"completed", "completed_partial"}
_PAGE_MAX = 100


class APIError(Exception):
    """A safe HTTP error. The message is already suitable for a client."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        run_id: UUID | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable
        self.run_id = run_id


class ErrorDetail(BaseModel):
    """One documented API error."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    run_id: str | None = None
    retryable: bool


class ErrorResponse(BaseModel):
    """The error document returned by the research routes."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


class CharacteristicInput(BaseModel):
    """One requested company characteristic."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=IDENTIFIER.pattern)
    value: Literal["true", "false"]


class CompanyCharacteristics(BaseModel):
    """Structured characteristics. An empty list omits commercial fit."""

    model_config = ConfigDict(extra="forbid")

    attributes: list[CharacteristicInput] = Field(default_factory=list, max_length=20)


class ResearchLimits(BaseModel):
    """Optional ceilings. Every value can only be lower than the approved budget."""

    model_config = ConfigDict(extra="forbid")

    max_iterations: int | None = Field(default=None, ge=0, le=3)
    target_qualified: int | None = Field(default=None, ge=0, le=10)
    max_discovered_companies: int | None = Field(default=None, ge=0, le=25)
    max_search_queries: int | None = Field(default=None, ge=0, le=12)
    max_results_per_query: int | None = Field(default=None, ge=0, le=5)
    max_pages_per_company: int | None = Field(default=None, ge=0, le=4)
    max_page_bytes: int | None = Field(default=None, ge=0, le=1_000_000)
    max_llm_calls: int | None = Field(default=None, ge=0, le=40)
    max_runtime_seconds: int | None = Field(default=None, ge=0, le=600)
    fetch_concurrency: int | None = Field(default=None, ge=0, le=4)
    llm_concurrency: int | None = Field(default=None, ge=0, le=2)
    http_connect_timeout_seconds: int | None = Field(default=None, ge=0, le=5)
    http_read_timeout_seconds: int | None = Field(default=None, ge=0, le=20)
    max_redirects: int | None = Field(default=None, ge=0, le=3)
    max_attempts: int | None = Field(default=None, ge=0, le=3)
    llm_timeout_seconds: int | None = Field(default=None, ge=0, le=60)


class CreateResearchRun(BaseModel):
    """The documented create body. Clients cannot raise budget ceilings."""

    model_config = ConfigDict(extra="forbid")

    industry_id: str = Field(pattern=IDENTIFIER.pattern)
    product_description: str = Field(min_length=1, max_length=5000)
    target_geography: GeographicConstraint
    buyer_categories: list[str] = Field(default_factory=list, max_length=20)
    company_characteristics: CompanyCharacteristics = Field(default_factory=CompanyCharacteristics)
    limits: ResearchLimits | None = None


class CreatedRun(BaseModel):
    """The identifier returned before research finishes."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    status: str


class ResearchProgress(BaseModel):
    """Counts from persisted rows and the last recorded provider usage."""

    model_config = ConfigDict(extra="forbid")

    stage: str | None
    queries_executed: int
    search_budget_consumed: int
    companies_discovered: int
    unique_companies: int
    companies_researched: int
    qualified_companies: int
    provider_usage: dict[str, int]


class ResearchRunStatus(BaseModel):
    """Status, timing, pack identity, and progress for one run."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    status: str
    stop_reason: str | None
    error_code: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    industry_id: str
    industry_pack_version: int
    industry_pack_hash: str
    provider_mode: ProviderModeName
    fixture_notice: str
    progress: ResearchProgress
    queries: list[QueryView] = Field(default_factory=list)
    discovery_records: list[DiscoveryView] = Field(default_factory=list)
    checkpoints: list[CheckpointView] = Field(default_factory=list)


class ResearchRunList(BaseModel):
    """One page of recent runs."""

    model_config = ConfigDict(extra="forbid")

    runs: list[ResearchRunStatus]
    limit: int
    offset: int


class QueryView(BaseModel):
    """One executed search, including why it was chosen."""

    model_config = ConfigDict(extra="forbid")

    iteration: int
    text: str
    intent: str
    rationale: str


class DiscoveryView(BaseModel):
    """A publisher or named lead that is not presented as a confirmed company."""

    model_config = ConfigDict(extra="forbid")

    source_url: str
    publisher_domain: str
    source_class: str
    title: str
    lead_name: str | None
    outcome: str
    note: str


class CheckpointView(BaseModel):
    """One short workflow checkpoint. It does not contain page bodies or secrets."""

    model_config = ConfigDict(extra="forbid")

    node_name: str
    sequence: int
    state: dict[str, str]


class FetchFailureView(BaseModel):
    """A sanitized page-retrieval failure."""

    model_config = ConfigDict(extra="forbid")

    url: str
    error_category: str
    http_status: int | None
    robots_outcome: str
    redirect_outcome: str
    attempt_count: int
    elapsed_ms: int
    retryable: bool


class EvidenceView(BaseModel):
    """A source URL, the stored excerpt, and the time it was retrieved."""

    model_config = ConfigDict(extra="forbid")

    url: str
    source_type: str
    excerpt: str
    retrieved_at: datetime
    content_quality: str = "unassessed"


class SignalView(BaseModel):
    """A stored buying signal."""

    model_config = ConfigDict(extra="forbid")

    signal_type: str
    directness: str
    summary: str
    source_date: str | None


class ClaimView(BaseModel):
    """A stored claim. Verified and inferred claims stay distinct."""

    model_config = ConfigDict(extra="forbid")

    claim_type: str
    value: str
    status: str


class CompanyResult(BaseModel):
    """One persisted company. Fixture companies are not real buyers."""

    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    canonical_name: str
    canonical_domain: str | None
    us_presence: str | None
    geographies: list[str]
    buyer_roles: list[str]
    qualification: str
    score_earned: int | None
    score_applicable: int | None
    normalized_score: str
    score_breakdown: dict[str, int]
    qualification_reasons: list[str]
    evidence: list[EvidenceView]
    buying_signals: list[SignalView]
    claims: list[ClaimView]
    provider_mode: ProviderModeName
    fixture_notice: str
    identity_status: str = "provisional"
    fetch_failures: list[FetchFailureView] = Field(default_factory=list)
    processing_status: str = "scored"
    content_quality: str | None = None
    extraction_outcome: str | None = None


class CompanyPage(BaseModel):
    """A page of companies in deterministic rank order."""

    model_config = ConfigDict(extra="forbid")

    companies: list[CompanyResult]
    limit: int
    offset: int


class IndustrySummary(BaseModel):
    """A pack loaded at startup."""

    model_config = ConfigDict(extra="forbid")

    id: str
    display_name: str
    version: int
    content_hash: str
    buyer_roles: list[str]


class IndustryList(BaseModel):
    """Packs available to a research run."""

    model_config = ConfigDict(extra="forbid")

    industries: list[IndustrySummary]
    demo_mode: bool
    provider_mode: ProviderModeName


_ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}


@router.get("/api/v1/industries", response_model=IndustryList)
def list_industries(request: Request) -> IndustryList:
    """List the industry packs loaded for this process."""
    packs: dict[str, IndustryPack] = request.app.state.industry_packs
    return IndustryList(
        industries=[_industry_summary(pack) for pack in packs.values()],
        demo_mode=_demo_mode(request),
        provider_mode=_process_mode(request),
    )


@router.get(
    "/api/v1/industries/{industry_id}",
    response_model=IndustrySummary,
    responses={404: {"model": ErrorResponse}},
)
def read_industry(industry_id: str, request: Request) -> IndustrySummary:
    """Return one pack summary."""
    pack = _pack(request, industry_id)
    return _industry_summary(pack)


@router.post(
    "/api/v1/research-runs",
    status_code=202,
    response_model=CreatedRun,
    responses=_ERRORS,
)
async def create_research_run(
    body: CreateResearchRun,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CreatedRun:
    """Persist a queued run and schedule it. The workflow is not awaited."""
    pack = _pack(request, body.industry_id)
    product = _product(body, pack)
    limits = _limits(body.limits)
    key = _idempotency_key(idempotency_key)
    digest = _request_hash(body)
    factory = _factory(request)
    if key is not None:
        existing = _find_existing(factory, key, digest)
        if existing is not None:
            return CreatedRun(id=existing.id, status=existing.status)
    jobs: ResearchJobs = request.app.state.jobs
    if jobs.active_count >= jobs.max_active:
        raise APIError(
            429,
            "conflict",
            "the research run limit for this process has been reached",
            retryable=True,
        )
    created, inserted = _insert_run(
        factory,
        pack,
        body,
        product,
        limits,
        key,
        digest,
        _process_mode(request),
    )
    if not inserted:
        return CreatedRun(id=created.id, status=created.status)
    started = await jobs.submit(
        created.id,
        lambda: _execute(request, created.id, product, pack, limits),
    )
    if not started:
        _close_rejected(factory, created.id)
        raise APIError(
            429,
            "conflict",
            "the research run limit for this process has been reached",
            retryable=True,
        )
    return CreatedRun(id=created.id, status="queued")


@router.get("/api/v1/research-runs", response_model=ResearchRunList, responses=_ERRORS)
def list_research_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=_PAGE_MAX),
    offset: int = Query(default=0, ge=0, le=10_000),
) -> ResearchRunList:
    """Return recent runs. The page size is capped."""
    factory = _factory(request)
    try:
        with transaction(factory) as store:
            runs = store.list_runs(limit=limit, offset=offset)
            statuses = [_status(store, run, _notice_for(run.provider_mode)) for run in runs]
    except SQLAlchemyError as exc:
        raise _database_error() from exc
    return ResearchRunList(runs=statuses, limit=limit, offset=offset)


@router.get(
    "/api/v1/research-runs/{run_id}",
    response_model=ResearchRunStatus,
    responses=_ERRORS,
)
def read_research_run(run_id: UUID, request: Request) -> ResearchRunStatus:
    """Return status and progress for one run."""
    factory = _factory(request)
    try:
        with transaction(factory) as store:
            run = _require_run(store, run_id)
            return _status(store, run, _notice_for(run.provider_mode))
    except SQLAlchemyError as exc:
        raise _database_error() from exc


@router.post(
    "/api/v1/research-runs/{run_id}/cancel",
    status_code=202,
    response_model=CreatedRun,
    responses=_ERRORS,
)
async def cancel_research_run(run_id: UUID, request: Request) -> CreatedRun:
    """Cancel a queued or running run. A terminal run returns 409."""
    factory = _factory(request)
    try:
        with transaction(factory) as store:
            _require_run(store, run_id)
            record, changed = store.request_cancel(run_id)
    except SQLAlchemyError as exc:
        raise _database_error() from exc
    if not changed:
        raise APIError(409, "conflict", "research run is already terminal", run_id=run_id)
    jobs: ResearchJobs = request.app.state.jobs
    task = jobs.get(run_id)
    if task is not None and not task.done():
        task.cancel()
    return CreatedRun(id=record.id, status=record.status)


@router.get(
    "/api/v1/research-runs/{run_id}/companies",
    response_model=CompanyPage,
    responses=_ERRORS,
)
def list_companies(
    run_id: UUID,
    request: Request,
    limit: int = Query(default=20, ge=1, le=_PAGE_MAX),
    offset: int = Query(default=0, ge=0, le=10_000),
) -> CompanyPage:
    """Return companies in rank order."""
    factory = _factory(request)
    try:
        with transaction(factory) as store:
            run = _require_run(store, run_id)
            ranked = _ranked(store, run_id)
            page = ranked[offset : offset + limit]
            companies = [_company_from_loaded(item, run.provider_mode) for item in page]
    except SQLAlchemyError as exc:
        raise _database_error() from exc
    return CompanyPage(companies=companies, limit=limit, offset=offset)


@router.get(
    "/api/v1/research-runs/{run_id}/companies/{company_id}",
    response_model=CompanyResult,
    responses=_ERRORS,
)
def read_company(run_id: UUID, company_id: UUID, request: Request) -> CompanyResult:
    """Return one company, including claims and evidence."""
    factory = _factory(request)
    try:
        with transaction(factory) as store:
            run = _require_run(store, run_id)
            matched = [item for item in _ranked(store, run_id) if item.company_id == company_id]
            if not matched:
                found = None
            else:
                found = _company_from_loaded(matched[0], run.provider_mode)
    except SQLAlchemyError as exc:
        raise _database_error() from exc
    if found is None:
        raise APIError(404, "run_not_found", "company was not found in this run", run_id=run_id)
    return found


@router.get(
    "/api/v1/research-runs/{run_id}/export.csv",
    responses={200: {"content": {"text/csv": {}}}, **_ERRORS},
)
def export_csv(run_id: UUID, request: Request) -> Response:
    """Export persisted companies. A run that is still active returns 409."""
    factory = _factory(request)
    try:
        with transaction(factory) as store:
            run = _require_run(store, run_id)
            if run.status not in _EXPORTABLE:
                raise APIError(
                    409,
                    "conflict",
                    "csv export is available after the run completes",
                    run_id=run_id,
                )
            rows = [_csv_row(item, run_id, run.provider_mode) for item in _ranked(store, run_id)]
    except SQLAlchemyError as exc:
        raise _database_error() from exc
    filename = f"research-run-{run_id}.csv"
    return Response(
        content=render_csv(rows).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@dataclass
class _Loaded:
    company_id: UUID
    name: str
    domain: str | None
    roles: list[str]
    qualification: str
    earned: int | None
    applicable: int | None
    components: dict[str, int]
    explanation: str
    us_presence: str | None
    geographies: list[str]
    evidence: list[EvidenceView]
    signals: list[SignalView]
    claims: list[ClaimView]
    identity_status: str = "provisional"
    fetch_failures: list[FetchFailureView] = field(default_factory=list)
    processing_status: str = "scored"
    content_quality: str | None = None
    extraction_outcome: str | None = None


async def _execute(
    request: Request,
    run_id: UUID,
    product: ProductInput,
    pack: IndustryPack,
    limits: BudgetLimits,
) -> None:
    factory = request.app.state.session_factory
    registry: ProviderRegistry = request.app.state.providers
    sessions = DatabaseSessions(factory)

    def on_progress(stage: str, usage: dict[str, int]) -> None:
        try:
            with transaction(factory) as store:
                store.update_progress(run_id, stage, usage)
        except SQLAlchemyError:
            logger.error("progress update failed", extra={"run_id": str(run_id)})

    try:
        provider_run = registry.open_run(str(run_id), limits=limits)
        await run_research(
            product=product,
            pack=pack,
            run=provider_run,
            sessions=sessions,
            now=datetime.now(UTC),
            existing_run_id=run_id,
            on_progress=on_progress,
        )
    except asyncio.CancelledError:
        _settle(factory, run_id, cancelled=True)
        raise
    except Exception:
        _settle(factory, run_id, cancelled=False)
        raise


def _settle(factory: sessionmaker[Session], run_id: UUID, *, cancelled: bool) -> None:
    try:
        with transaction(factory) as store:
            current = store.get_run(run_id)
            if current is None or current.status in _TERMINAL:
                return
            if cancelled:
                store.request_cancel(run_id)
                return
            store.finish_run(
                run_id,
                status="failed",
                stop_reason="provider_failure",
                error_code="workflow_error",
            )
    except SQLAlchemyError:
        logger.error("research status update failed", extra={"run_id": str(run_id)})


def _close_rejected(factory: sessionmaker[Session], run_id: UUID) -> None:
    with transaction(factory) as store:
        store.finish_run(
            run_id,
            status="failed",
            stop_reason="conflict",
            error_code="conflict",
        )


def _find_existing(
    factory: sessionmaker[Session],
    key: str,
    digest: str,
) -> ResearchRunRecord | None:
    try:
        with transaction(factory) as store:
            found = store.find_by_idempotency_key(key)
    except SQLAlchemyError as exc:
        raise _database_error() from exc
    if found is None:
        return None
    if found.request_hash != digest:
        raise APIError(
            409,
            "conflict",
            "idempotency key was reused with a different request",
        )
    return found


def _insert_run(
    factory: sessionmaker[Session],
    pack: IndustryPack,
    body: CreateResearchRun,
    product: ProductInput,
    limits: BudgetLimits,
    key: str | None,
    digest: str,
    provider_mode: ProviderModeName,
) -> tuple[ResearchRunRecord, bool]:
    """Insert a run. A matching idempotency collision returns the original row."""
    draft = NewResearchRun(
        industry_id=pack.id,
        industry_pack_version=pack.version,
        industry_pack_hash=pack.content_hash,
        status="queued",
        input_payload={
            "industry_id": product.industry_id,
            "product_description": product.product_description,
            "buyer_categories": ",".join(product.buyer_categories),
            "country": body.target_geography.country,
        },
        budgets={
            name: value for name, value in limits.model_dump().items() if isinstance(value, int)
        },
        idempotency_key=key,
        request_hash=digest if key is not None else None,
        progress_stage="queued",
        provider_mode=provider_mode,
    )
    try:
        with transaction(factory) as store:
            return store.create_run(draft), True
    except IntegrityError as exc:
        if key is None:
            raise APIError(409, "conflict", "research run could not be created") from exc
        collided = _find_existing(factory, key, digest)
        if collided is None:
            raise APIError(
                409,
                "conflict",
                "idempotency key was reused with a different request",
            ) from exc
        return collided, False
    except SQLAlchemyError as exc:
        raise _database_error() from exc


def _product(body: CreateResearchRun, pack: IndustryPack) -> ProductInput:
    roles = {role.id: role for role in pack.roles}
    categories = list(body.buyer_categories)
    if categories:
        unknown = [
            item for item in categories if item not in roles or not roles[item].buyer_compatible
        ]
        if unknown:
            raise APIError(
                400,
                "validation_error",
                "buyer categories must be buyer-compatible pack roles",
            )
    else:
        categories = [role.id for role in pack.roles if role.buyer_compatible]
    known = {item.id for item in pack.characteristics}
    selected: list[str] = []
    for attribute in body.company_characteristics.attributes:
        if attribute.name not in known:
            raise APIError(400, "validation_error", "unknown company characteristic")
        if attribute.value == "true" and attribute.name not in selected:
            selected.append(attribute.name)
    if len(body.buyer_categories) != len(set(body.buyer_categories)):
        raise APIError(400, "validation_error", "identifiers must not contain duplicates")
    try:
        return ProductInput(
            industry_id=body.industry_id,
            product_description=body.product_description,
            geography=body.target_geography,
            buyer_categories=categories,
            characteristics=selected,
        )
    except ValidationError as exc:
        raise APIError(400, "validation_error", _validation_message(exc)) from exc


def _limits(value: ResearchLimits | None) -> BudgetLimits:
    if value is None:
        return BudgetLimits()
    overrides = {name: item for name, item in value.model_dump().items() if item is not None}
    try:
        return BudgetLimits.model_validate(overrides)
    except ValidationError as exc:
        raise APIError(400, "validation_error", _validation_message(exc)) from exc


def _idempotency_key(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if cleaned == "" or len(cleaned) > 200 or any(char in cleaned for char in "\r\n"):
        raise APIError(400, "validation_error", "Idempotency-Key must be 1 to 200 characters")
    return cleaned


def _request_hash(body: CreateResearchRun) -> str:
    encoded = json.dumps(body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _pack(request: Request, industry_id: str) -> IndustryPack:
    packs: dict[str, IndustryPack] = request.app.state.industry_packs
    pack = packs.get(industry_id)
    if pack is None:
        raise APIError(404, "industry_not_found", "industry pack was not found")
    return pack


def _factory(request: Request) -> sessionmaker[Session]:
    factory = request.app.state.session_factory
    if not isinstance(factory, sessionmaker):
        raise APIError(503, "not_configured", "database is not configured", retryable=True)
    return factory


def _database_error() -> APIError:
    return APIError(503, "database_unavailable", "database request failed", retryable=True)


def _require_run(store: ResearchStore, run_id: UUID) -> ResearchRunRecord:
    run = store.get_run(run_id)
    if run is None:
        raise APIError(404, "run_not_found", "research run was not found", run_id=run_id)
    return run


def _demo_mode(request: Request) -> bool:
    settings = request.app.state.settings
    return isinstance(settings, Settings) and settings.demo_mode


def _process_mode(request: Request) -> ProviderModeName:
    registry = getattr(request.app.state, "providers", None)
    mode = getattr(registry, "mode", None)
    if mode == "demo":
        return "demo"
    if mode == "live":
        return "live"
    if mode == "fake":
        return "fake"
    if _demo_mode(request):
        return "demo"
    return "fake"


def _notice_for(mode: str) -> str:
    if mode == "demo":
        return DEMO_FIXTURE_NOTICE
    if mode == "live":
        return LIVE_NOTICE
    return FIXTURE_NOTICE


def _status(store: ResearchStore, run: ResearchRunRecord, notice: str) -> ResearchRunStatus:
    counts = store.progress_counts(run.id)
    usage = {key: int(value) for key, value in run.usage.items()}
    discovered = usage.get("companies_discovered", counts["companies_researched"])
    tracked = (
        "search",
        "fetch",
        "procurement",
        "llm",
        "llm_input_tokens",
        "llm_output_tokens",
        "search_reported_credits",
        "search_failed",
        "fetch_failed",
        "llm_failed",
        "procurement_failed",
        "discovery_records",
        "fetch_failures",
        "provisional_companies",
        "unprocessed_companies",
    )
    provider = {key: usage[key] for key in tracked if key in usage}
    for key in ("search", "fetch", "procurement", "llm"):
        provider.setdefault(key, 0)
    return ResearchRunStatus(
        id=run.id,
        status=run.status,
        stop_reason=run.stop_reason,
        error_code=run.error_code,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        industry_id=run.industry_id,
        industry_pack_version=run.industry_pack_version,
        industry_pack_hash=run.industry_pack_hash,
        provider_mode=_stored_provider_mode(run.provider_mode),
        fixture_notice=notice,
        progress=ResearchProgress(
            stage=run.progress_stage,
            queries_executed=counts["queries_executed"],
            search_budget_consumed=provider["search"],
            companies_discovered=discovered,
            unique_companies=discovered,
            companies_researched=counts["companies_researched"],
            qualified_companies=counts["qualified_companies"],
            provider_usage=provider,
        ),
        queries=[
            QueryView(iteration=iteration, text=text, intent=intent, rationale=rationale)
            for iteration, text, intent, rationale in store.list_search_query_details(run.id)
        ],
        discovery_records=[
            DiscoveryView(
                source_url=row.source_url,
                publisher_domain=row.publisher_domain,
                source_class=row.source_class,
                title=row.title,
                lead_name=row.lead_name,
                outcome=row.outcome,
                note=row.note,
            )
            for row in store.list_discovery_records(run.id)
        ],
        checkpoints=[
            CheckpointView(node_name=name, sequence=sequence, state=state)
            for name, sequence, state in store.list_checkpoints(run.id)
        ],
    )


def _ranked(store: ResearchStore, run_id: UUID) -> list[_Loaded]:
    loaded: list[_Loaded] = []
    for item in store.list_run_companies(run_id):
        company = store.get_company(item.company_id)
        if company is None:
            continue
        roles = [role.role for role in store.list_roles(run_id=run_id, company_id=item.company_id)]
        evidence = [
            EvidenceView(
                url=row.url,
                source_type=row.source_type,
                excerpt=row.excerpt,
                retrieved_at=row.retrieved_at,
                content_quality=row.content_quality,
            )
            for row in store.list_evidence(run_id=run_id, company_id=item.company_id)
        ]
        signals = [
            SignalView(
                signal_type=row.signal_type,
                directness=row.directness,
                summary=row.summary,
                source_date=row.source_date.isoformat() if row.source_date else None,
            )
            for row in store.list_buying_signals(run_id=run_id, company_id=item.company_id)
        ]
        claims = [
            ClaimView(claim_type=row.claim_type, value=row.value, status=row.status)
            for row in store.list_claims(run_id=run_id, company_id=item.company_id)
        ]
        loaded.append(
            _Loaded(
                company_id=company.id,
                name=company.canonical_name,
                domain=company.canonical_domain,
                roles=roles,
                qualification=item.qualification,
                earned=item.score_earned,
                applicable=item.score_applicable,
                components=dict(item.component_scores),
                explanation=item.explanation,
                us_presence=company.us_presence,
                geographies=list(company.geographies),
                evidence=evidence,
                signals=signals,
                claims=claims,
                identity_status=item.identity_status,
                processing_status=item.processing_status,
                content_quality=item.content_quality,
                extraction_outcome=item.extraction_outcome,
                fetch_failures=[
                    FetchFailureView(
                        url=attempt.url,
                        error_category=attempt.error_category,
                        http_status=attempt.http_status,
                        robots_outcome=attempt.robots_outcome,
                        redirect_outcome=attempt.redirect_outcome,
                        attempt_count=attempt.attempt_count,
                        elapsed_ms=attempt.elapsed_ms,
                        retryable=attempt.retryable,
                    )
                    for attempt in store.list_fetch_attempts(run_id, item.company_id)
                ],
            )
        )
    qualified = [item for item in loaded if item.qualification == "qualified"]
    unprocessed = [item for item in loaded if item.qualification == "unprocessed"]
    others = [item for item in loaded if item.qualification not in {"qualified", "unprocessed"}]
    return _order(qualified) + _order(others) + unprocessed


def _order(items: list[_Loaded]) -> list[_Loaded]:
    return rank_companies(
        items,
        earned=lambda item: 0 if item.earned is None else item.earned,
        applicable=lambda item: 0 if item.applicable is None else item.applicable,
        domain=lambda item: item.domain,
        company_id=lambda item: str(item.company_id),
    )


def _company_from_loaded(item: _Loaded, mode: str) -> CompanyResult:
    return CompanyResult(
        company_id=item.company_id,
        canonical_name=item.name,
        canonical_domain=item.domain,
        us_presence=item.us_presence,
        geographies=item.geographies,
        buyer_roles=item.roles,
        qualification=item.qualification,
        score_earned=item.earned,
        score_applicable=item.applicable,
        normalized_score=_normalized(item.earned, item.applicable),
        score_breakdown=item.components,
        qualification_reasons=_reasons(item.explanation, item.qualification),
        evidence=item.evidence,
        buying_signals=item.signals,
        claims=item.claims,
        provider_mode=_stored_provider_mode(mode),
        fixture_notice=_notice_for(mode),
        identity_status=item.identity_status,
        fetch_failures=item.fetch_failures,
        processing_status=item.processing_status,
        content_quality=item.content_quality,
        extraction_outcome=item.extraction_outcome,
    )


def _csv_row(item: _Loaded, run_id: UUID, mode: str) -> CsvCompany:
    components = item.components
    commercial = components.get("commercial_fit")
    urls = [
        evidence.url
        for evidence in item.evidence
        if evidence.source_type in {"page_extract", "procurement_notice"}
    ]
    direct = [signal.summary for signal in item.signals if signal.directness == "direct"]
    top = direct[0] if direct else (item.signals[0].summary if item.signals else "")
    blank = item.qualification == "unprocessed"
    return CsvCompany(
        company_name=item.name,
        primary_domain=item.domain or "",
        qualification=item.qualification,
        score="" if blank else _normalized(item.earned, item.applicable),
        roles="; ".join(item.roles),
        us_presence=item.us_presence or "",
        geography="; ".join(item.geographies),
        product_relevance="" if blank else str(components.get("product_relevance", 0)),
        buyer_role_score="" if blank else str(components.get("buyer_role_compatibility", 0)),
        geographic_score="" if blank else str(components.get("geographic_relevance", 0)),
        commercial_fit_score="" if commercial is None or blank else str(commercial),
        signal_score="" if blank else str(components.get("buying_signal_strength", 0)),
        evidence_score="" if blank else str(components.get("evidence_quality", 0)),
        top_signal=top,
        evidence_urls=" | ".join(urls),
        run_id=str(run_id),
        provider_mode=_stored_provider_mode(mode),
    )


def _stored_provider_mode(mode: str) -> ProviderModeName:
    if mode == "demo":
        return "demo"
    if mode == "live":
        return "live"
    return "fake"


def _reasons(explanation: str, qualification: str) -> list[str]:
    if "failed=" in explanation:
        text = explanation.split("failed=", 1)[1]
        return [part.strip() for part in text.split(",") if part.strip()]
    if qualification == "qualified" or explanation == "":
        return []
    return [explanation]


def _normalized(earned: int | None, applicable: int | None) -> str:
    if earned is None or applicable is None:
        return "Not scored"
    if applicable <= 0:
        return "0.0"
    scaled = (Decimal(earned) * Decimal(100) / Decimal(applicable)).quantize(
        Decimal("0.1"),
        rounding=ROUND_HALF_UP,
    )
    return f"{scaled:.1f}"


def _industry_summary(pack: IndustryPack) -> IndustrySummary:
    return IndustrySummary(
        id=pack.id,
        display_name=pack.display_name,
        version=pack.version,
        content_hash=pack.content_hash,
        buyer_roles=[role.id for role in pack.roles if role.buyer_compatible],
    )


def _validation_message(exc: ValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "request validation failed"
    raw = errors[0].get("msg", "request validation failed")
    if isinstance(raw, str):
        return raw.removeprefix("Value error, ")
    return "request validation failed"
