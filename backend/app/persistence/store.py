"""Session-scoped persistence. Callers commit through `transaction`."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.persistence.errors import PersistenceError
from app.persistence.models import (
    BuyingSignalRow,
    CheckpointRow,
    ClaimEvidenceRow,
    ClaimRow,
    CompanyRoleRow,
    CompanyRow,
    DiscoveryRecordRow,
    EvidenceRow,
    FetchAttemptRow,
    IdealCustomerProfileRow,
    ProductProfileRow,
    ResearchRunRow,
    RoleEvidenceRow,
    RunCompanyRow,
    SearchQueryRow,
    SearchResultRow,
)
from app.persistence.records import (
    BuyingSignalRecord,
    ClaimRecord,
    CompanyRecord,
    CompanyRoleRecord,
    EvidenceRecord,
    NewBuyingSignal,
    NewClaim,
    NewCompany,
    NewCompanyRole,
    NewEvidence,
    NewResearchRun,
    NewRunCompany,
    ProvenanceRecord,
    ResearchRunRecord,
    RunCompanyRecord,
    assert_verified_evidence,
)

_TERMINAL = {"completed", "completed_partial", "failed", "cancelled"}


class ResearchStore:
    """Write and read the run, company, evidence, claim, role, and signal rows."""

    def __init__(self, session: Session, *, now: Callable[[], datetime] | None = None) -> None:
        self._session = session
        self._now = now or (lambda: datetime.now(UTC))

    def create_run(self, draft: NewResearchRun) -> ResearchRunRecord:
        """Insert a run and return it with its internal id."""
        row = ResearchRunRow(
            id=uuid4(),
            created_at=self._now(),
            started_at=None,
            finished_at=None,
            **draft.model_dump(),
        )
        self._session.add(row)
        self._session.flush()
        return _run_record(row)

    def get_run(self, run_id: UUID) -> ResearchRunRecord | None:
        """Return one run, or None when the id is unknown."""
        row = self._session.get(ResearchRunRow, run_id)
        if row is None:
            return None
        return _run_record(row)

    def create_company(self, draft: NewCompany) -> CompanyRecord:
        """Insert a company. The id is new even when the domain is absent."""
        moment = self._now()
        row = CompanyRow(
            id=uuid4(),
            created_at=moment,
            updated_at=moment,
            **draft.model_dump(),
        )
        self._session.add(row)
        self._session.flush()
        return _company_record(row)

    def get_company(self, company_id: UUID) -> CompanyRecord | None:
        """Return one company by its internal id."""
        row = self._session.get(CompanyRow, company_id)
        if row is None:
            return None
        return _company_record(row)

    def add_evidence(self, draft: NewEvidence) -> EvidenceRecord:
        """Attach evidence to a company inside one run."""
        self._require_pair(draft.run_id, draft.company_id)
        row = EvidenceRow(id=uuid4(), **draft.model_dump())
        self._session.add(row)
        self._session.flush()
        return _evidence_record(row)

    def list_evidence(self, *, run_id: UUID, company_id: UUID) -> list[EvidenceRecord]:
        """Return evidence for one company in one run, oldest retrieval first."""
        rows = self._session.scalars(
            select(EvidenceRow)
            .where(EvidenceRow.run_id == run_id, EvidenceRow.company_id == company_id)
            .order_by(EvidenceRow.retrieved_at, EvidenceRow.id)
        )
        return [_evidence_record(row) for row in rows]

    def add_claim(self, draft: NewClaim) -> ClaimRecord:
        """Store a claim and the evidence ids it cites."""
        evidence = self._load_evidence(draft.run_id, draft.company_id, draft.evidence_ids)
        assert_verified_evidence(draft.status, [row.source_type for row in evidence])
        row = ClaimRow(
            id=uuid4(),
            company_id=draft.company_id,
            run_id=draft.run_id,
            claim_type=draft.claim_type,
            value=draft.value,
            status=draft.status,
            provenance=draft.provenance.model_dump(),
        )
        self._session.add(row)
        self._session.flush()
        for item in evidence:
            self._session.add(ClaimEvidenceRow(claim_id=row.id, evidence_id=item.id))
        self._session.flush()
        return _claim_record(row, draft.evidence_ids)

    def list_claims(self, *, run_id: UUID, company_id: UUID) -> list[ClaimRecord]:
        """Return claims for one company in one run."""
        rows = self._session.scalars(
            select(ClaimRow)
            .where(ClaimRow.run_id == run_id, ClaimRow.company_id == company_id)
            .order_by(ClaimRow.id)
        )
        return [_claim_record(row, self._claim_evidence_ids(row.id)) for row in rows]

    def add_roles(self, drafts: list[NewCompanyRole]) -> list[CompanyRoleRecord]:
        """Store every role. One company may have more than one."""
        stored: list[CompanyRoleRecord] = []
        for draft in drafts:
            evidence = self._load_evidence(draft.run_id, draft.company_id, draft.evidence_ids)
            row = CompanyRoleRow(
                id=uuid4(),
                company_id=draft.company_id,
                run_id=draft.run_id,
                role=draft.role,
                status=draft.status,
                provenance=draft.provenance.model_dump(),
            )
            self._session.add(row)
            self._session.flush()
            for item in evidence:
                self._session.add(RoleEvidenceRow(role_id=row.id, evidence_id=item.id))
            stored.append(_role_record(row, draft.evidence_ids))
        self._session.flush()
        return stored

    def list_roles(self, *, run_id: UUID, company_id: UUID) -> list[CompanyRoleRecord]:
        """Return role assignments for one company in one run."""
        rows = self._session.scalars(
            select(CompanyRoleRow)
            .where(CompanyRoleRow.run_id == run_id, CompanyRoleRow.company_id == company_id)
            .order_by(CompanyRoleRow.role)
        )
        return [_role_record(row, self._role_evidence_ids(row.id)) for row in rows]

    def add_buying_signal(self, draft: NewBuyingSignal) -> BuyingSignalRecord:
        """Store a signal that cites evidence from the same company and run."""
        self._load_evidence(draft.run_id, draft.company_id, [draft.evidence_id])
        row = BuyingSignalRow(id=uuid4(), **draft.model_dump())
        self._session.add(row)
        self._session.flush()
        return _signal_record(row)

    def list_buying_signals(self, *, run_id: UUID, company_id: UUID) -> list[BuyingSignalRecord]:
        """Return signals for one company in one run."""
        rows = self._session.scalars(
            select(BuyingSignalRow)
            .where(BuyingSignalRow.run_id == run_id, BuyingSignalRow.company_id == company_id)
            .order_by(BuyingSignalRow.id)
        )
        return [_signal_record(row) for row in rows]

    def save_run_company(self, draft: NewRunCompany) -> RunCompanyRecord:
        """Store the per-run qualification view."""
        self._require_pair(draft.run_id, draft.company_id)
        row = RunCompanyRow(**draft.model_dump())
        self._session.add(row)
        self._session.flush()
        return RunCompanyRecord.model_validate(
            {
                "run_id": row.run_id,
                "company_id": row.company_id,
                "qualification": row.qualification,
                "score_earned": row.score_earned,
                "score_applicable": row.score_applicable,
                "component_scores": dict(row.component_scores),
                "explanation": row.explanation,
                "product_relevance_summary": row.product_relevance_summary,
                "identity_status": row.identity_status,
                "processing_status": row.processing_status,
                "content_quality": row.content_quality,
                "extraction_outcome": row.extraction_outcome,
            }
        )

    def finish_run(
        self,
        run_id: UUID,
        *,
        status: Literal[
            "queued",
            "running",
            "completed",
            "completed_partial",
            "failed",
            "cancelled",
        ],
        stop_reason: str,
        error_code: str | None = None,
        usage: dict[str, int] | None = None,
    ) -> ResearchRunRecord:
        """Record a terminal status. A finished run is not rewritten."""
        row = self._session.get(ResearchRunRow, run_id, with_for_update=True)
        if row is None:
            message = "research run does not exist"
            raise PersistenceError(message)
        if row.status in _TERMINAL:
            return _run_record(row)
        row.status = status
        row.stop_reason = stop_reason
        row.error_code = error_code
        if usage is not None:
            row.usage = usage
        row.progress_stage = status
        row.started_at = row.started_at or row.created_at
        row.finished_at = self._now()
        self._session.flush()
        return _run_record(row)

    def save_product_profile(
        self,
        *,
        run_id: UUID,
        attributes: list[str],
        use_cases: list[str],
        target_industries: list[str],
        commercial_requirements: list[str],
        provenance: dict[str, str | None],
    ) -> None:
        """Store the product profile for a run."""
        if self._session.get(ResearchRunRow, run_id) is None:
            message = "research run does not exist"
            raise PersistenceError(message)
        self._session.add(
            ProductProfileRow(
                id=uuid4(),
                run_id=run_id,
                schema_version="1",
                attributes=attributes,
                use_cases=use_cases,
                target_industries=target_industries,
                commercial_requirements=commercial_requirements,
                provenance=provenance,
            )
        )
        self._session.flush()

    def save_icp(
        self,
        *,
        run_id: UUID,
        buyer_categories: list[str],
        geography: dict[str, str],
        industries: list[str],
        characteristics: list[str],
        keywords: list[str],
        exclusion_criteria: list[str],
        provenance: dict[str, str | None],
    ) -> None:
        """Store the ideal customer profile for a run."""
        if self._session.get(ResearchRunRow, run_id) is None:
            message = "research run does not exist"
            raise PersistenceError(message)
        self._session.add(
            IdealCustomerProfileRow(
                id=uuid4(),
                run_id=run_id,
                buyer_categories=buyer_categories,
                geography=geography,
                industries=industries,
                characteristics=characteristics,
                keywords=keywords,
                exclusion_criteria=exclusion_criteria,
                provenance=provenance,
            )
        )
        self._session.flush()

    def add_search_query(
        self,
        *,
        run_id: UUID,
        iteration: int,
        query_text: str,
        intent: str = "role_search",
        rationale: str = "",
    ) -> UUID:
        """Store one issued query and return its id."""
        if self._session.get(ResearchRunRow, run_id) is None:
            message = "research run does not exist"
            raise PersistenceError(message)
        row = SearchQueryRow(
            id=uuid4(),
            run_id=run_id,
            iteration=iteration,
            query_text=query_text,
            intent=intent[:80] or "role_search",
            rationale=rationale[:1000],
        )
        self._session.add(row)
        self._session.flush()
        return row.id

    def add_search_result(
        self,
        *,
        query_id: UUID,
        title: str,
        url: str,
        snippet: str,
        rank: int | None,
        provider: str,
        retrieved_at: datetime,
        source_class: str = "unknown_source",
    ) -> None:
        """Store one provider result. The snippet is not verifying evidence."""
        self._session.add(
            SearchResultRow(
                id=uuid4(),
                query_id=query_id,
                title=title,
                url=url,
                snippet=snippet,
                rank=rank,
                provider=provider,
                retrieved_at=retrieved_at,
                source_class=source_class,
            )
        )
        self._session.flush()

    def find_company_by_domain(self, domain: str) -> CompanyRecord | None:
        """Return the company that already owns a canonical domain."""
        row = self._session.scalar(select(CompanyRow).where(CompanyRow.canonical_domain == domain))
        if row is None:
            return None
        return _company_record(row)

    def list_run_companies(self, run_id: UUID) -> list[RunCompanyRecord]:
        """Return every scored company for a run."""
        rows = self._session.scalars(
            select(RunCompanyRow)
            .where(RunCompanyRow.run_id == run_id)
            .order_by(RunCompanyRow.company_id)
        )
        return [
            RunCompanyRecord.model_validate(
                {
                    "run_id": row.run_id,
                    "company_id": row.company_id,
                    "qualification": row.qualification,
                    "score_earned": row.score_earned,
                    "score_applicable": row.score_applicable,
                    "component_scores": dict(row.component_scores),
                    "explanation": row.explanation,
                    "product_relevance_summary": row.product_relevance_summary,
                    "identity_status": row.identity_status,
                    "processing_status": row.processing_status,
                    "content_quality": row.content_quality,
                    "extraction_outcome": row.extraction_outcome,
                }
            )
            for row in rows
        ]

    def list_search_queries(self, run_id: UUID) -> list[tuple[UUID, int, str]]:
        """Return issued queries in insertion order."""
        rows = self._session.scalars(
            select(SearchQueryRow)
            .where(SearchQueryRow.run_id == run_id)
            .order_by(SearchQueryRow.iteration, SearchQueryRow.id)
        )
        return [(row.id, row.iteration, row.query_text) for row in rows]

    def list_search_query_details(self, run_id: UUID) -> list[tuple[int, str, str, str]]:
        """Return iteration, text, intent, and rationale for issued queries."""
        rows = self._session.scalars(
            select(SearchQueryRow)
            .where(SearchQueryRow.run_id == run_id)
            .order_by(SearchQueryRow.iteration, SearchQueryRow.id)
        )
        return [(row.iteration, row.query_text, row.intent, row.rationale) for row in rows]

    def list_checkpoints(self, run_id: UUID) -> list[tuple[str, int, dict[str, str]]]:
        """Return node name, sequence, and the short state stored for each checkpoint."""
        rows = self._session.scalars(
            select(CheckpointRow)
            .where(CheckpointRow.run_id == run_id)
            .order_by(CheckpointRow.sequence)
        )
        return [(row.node_name, row.sequence, dict(row.state)) for row in rows]

    def add_checkpoint(
        self,
        *,
        run_id: UUID,
        node_name: str,
        sequence: int,
        state: dict[str, str],
    ) -> None:
        """Store ids for one node. A repeated sequence does not create a second row."""
        existing = self._session.scalar(
            select(CheckpointRow).where(
                CheckpointRow.run_id == run_id,
                CheckpointRow.sequence == sequence,
            )
        )
        if existing is not None:
            return
        self._session.add(
            CheckpointRow(
                id=uuid4(),
                run_id=run_id,
                node_name=node_name[:80],
                sequence=sequence,
                state={key: str(value)[:500] for key, value in state.items()},
            )
        )
        self._session.flush()

    def add_discovery_record(
        self,
        *,
        run_id: UUID,
        source_url: str,
        publisher_domain: str,
        source_class: str,
        title: str,
        lead_name: str | None,
        outcome: str,
        note: str,
    ) -> None:
        """Store a publisher or named lead that is not a confirmed company."""
        self._session.add(
            DiscoveryRecordRow(
                id=uuid4(),
                run_id=run_id,
                source_url=source_url[:2048],
                publisher_domain=publisher_domain[:253],
                source_class=source_class,
                title=title[:300],
                lead_name=lead_name[:80] if lead_name else None,
                outcome=outcome,
                note=note[:300],
            )
        )
        self._session.flush()

    def set_discovery_lead(
        self,
        *,
        run_id: UUID,
        source_url: str,
        lead_name: str | None,
        outcome: str,
        note: str,
    ) -> None:
        """Attach a supported organization name without turning the publisher into a company."""
        row = self._session.scalar(
            select(DiscoveryRecordRow).where(
                DiscoveryRecordRow.run_id == run_id,
                DiscoveryRecordRow.source_url == source_url[:2048],
            )
        )
        if row is None:
            return
        row.lead_name = lead_name[:80] if lead_name else None
        row.outcome = outcome
        row.note = note[:300]
        self._session.flush()

    def list_discovery_records(self, run_id: UUID) -> list[DiscoveryRecordRow]:
        """Return discovery rows for one run in insertion order."""
        return list(
            self._session.scalars(
                select(DiscoveryRecordRow)
                .where(DiscoveryRecordRow.run_id == run_id)
                .order_by(DiscoveryRecordRow.id)
            )
        )

    def add_fetch_attempt(
        self,
        *,
        run_id: UUID,
        company_id: UUID | None,
        url: str,
        error_category: str,
        http_status: int | None,
        robots_outcome: str,
        redirect_outcome: str,
        attempt_count: int,
        elapsed_ms: int,
        retryable: bool,
    ) -> None:
        """Store a sanitized fetch failure. The response body is not copied."""
        self._session.add(
            FetchAttemptRow(
                id=uuid4(),
                run_id=run_id,
                company_id=company_id,
                url=url[:2048],
                error_category=error_category[:80],
                http_status=http_status,
                robots_outcome=robots_outcome[:32],
                redirect_outcome=redirect_outcome[:32],
                attempt_count=attempt_count,
                elapsed_ms=elapsed_ms,
                retryable=retryable,
            )
        )
        self._session.flush()

    def list_fetch_attempts(
        self,
        run_id: UUID,
        company_id: UUID | None = None,
    ) -> list[FetchAttemptRow]:
        """Return sanitized fetch failures for a run, optionally one company."""
        statement = select(FetchAttemptRow).where(FetchAttemptRow.run_id == run_id)
        if company_id is not None:
            statement = statement.where(FetchAttemptRow.company_id == company_id)
        return list(self._session.scalars(statement.order_by(FetchAttemptRow.id)))

    def find_by_idempotency_key(self, key: str) -> ResearchRunRecord | None:
        """Return the run stored for one idempotency key."""
        row = self._session.scalar(
            select(ResearchRunRow).where(ResearchRunRow.idempotency_key == key)
        )
        if row is None:
            return None
        return _run_record(row)

    def list_runs(self, *, limit: int, offset: int) -> list[ResearchRunRecord]:
        """Return recent runs, newest first."""
        rows = self._session.scalars(
            select(ResearchRunRow)
            .order_by(ResearchRunRow.created_at.desc(), ResearchRunRow.id)
            .limit(limit)
            .offset(offset)
        )
        return [_run_record(row) for row in rows]

    def mark_running(self, run_id: UUID) -> ResearchRunRecord:
        """Move a queued run to running. A terminal run is left unchanged."""
        row = self._locked_run(run_id)
        if row.status == "queued":
            row.status = "running"
            row.started_at = self._now()
            row.progress_stage = "planning"
            self._session.flush()
        return _run_record(row)

    def update_progress(self, run_id: UUID, stage: str, usage: dict[str, int]) -> None:
        """Record the latest stage. A terminal run is not reopened."""
        row = self._session.get(ResearchRunRow, run_id)
        if row is None or row.status in _TERMINAL:
            return
        row.progress_stage = stage[:40]
        row.usage = usage
        self._session.flush()

    def request_cancel(self, run_id: UUID) -> tuple[ResearchRunRecord, bool]:
        """Cancel a nonterminal run. The bool is false when the status was already terminal."""
        row = self._locked_run(run_id)
        if row.status in _TERMINAL:
            return _run_record(row), False
        row.status = "cancelled"
        row.stop_reason = "cancelled"
        row.error_code = "cancelled"
        row.progress_stage = "cancelled"
        row.finished_at = self._now()
        self._session.flush()
        return _run_record(row), True

    def fail_abandoned_runs(self) -> int:
        """Mark queued and running rows failed. This does not start them again."""
        rows = self._session.scalars(
            select(ResearchRunRow)
            .where(ResearchRunRow.status.in_(("queued", "running")))
            .with_for_update()
        ).all()
        moment = self._now()
        for row in rows:
            row.status = "failed"
            row.stop_reason = "process_interrupted"
            row.error_code = "process_interrupted"
            row.progress_stage = "failed"
            row.finished_at = moment
        if rows:
            self._session.flush()
        return len(rows)

    def progress_counts(self, run_id: UUID) -> dict[str, int]:
        """Return persisted query and company counts for one run."""
        queries = self._session.scalar(
            select(func.count()).select_from(SearchQueryRow).where(SearchQueryRow.run_id == run_id)
        )
        researched = self._session.scalar(
            select(func.count())
            .select_from(RunCompanyRow)
            .where(
                RunCompanyRow.run_id == run_id,
                RunCompanyRow.qualification != "unprocessed",
            )
        )
        qualified = self._session.scalar(
            select(func.count())
            .select_from(RunCompanyRow)
            .where(
                RunCompanyRow.run_id == run_id,
                RunCompanyRow.qualification == "qualified",
            )
        )
        return {
            "queries_executed": int(queries or 0),
            "companies_researched": int(researched or 0),
            "qualified_companies": int(qualified or 0),
        }

    def _locked_run(self, run_id: UUID) -> ResearchRunRow:
        row = self._session.get(ResearchRunRow, run_id, with_for_update=True)
        if row is None:
            message = "research run does not exist"
            raise PersistenceError(message)
        return row

    def _require_pair(self, run_id: UUID, company_id: UUID) -> None:
        if self._session.get(ResearchRunRow, run_id) is None:
            message = "research run does not exist"
            raise PersistenceError(message)
        if self._session.get(CompanyRow, company_id) is None:
            message = "company does not exist"
            raise PersistenceError(message)

    def _load_evidence(
        self,
        run_id: UUID,
        company_id: UUID,
        evidence_ids: list[UUID],
    ) -> list[EvidenceRow]:
        if not evidence_ids:
            return []
        rows = list(
            self._session.scalars(select(EvidenceRow).where(EvidenceRow.id.in_(evidence_ids)))
        )
        found = {row.id for row in rows}
        if found != set(evidence_ids):
            message = "evidence does not exist"
            raise PersistenceError(message)
        if any(row.run_id != run_id or row.company_id != company_id for row in rows):
            message = "evidence belongs to a different company or run"
            raise PersistenceError(message)
        by_id = {row.id: row for row in rows}
        return [by_id[item] for item in evidence_ids]

    def _claim_evidence_ids(self, claim_id: UUID) -> list[UUID]:
        rows = self._session.scalars(
            select(ClaimEvidenceRow.evidence_id).where(ClaimEvidenceRow.claim_id == claim_id)
        )
        return list(rows)

    def _role_evidence_ids(self, role_id: UUID) -> list[UUID]:
        rows = self._session.scalars(
            select(RoleEvidenceRow.evidence_id).where(RoleEvidenceRow.role_id == role_id)
        )
        return list(rows)


def build_engine(database_url: str) -> Engine:
    """Create an engine. The caller disposes it."""
    from sqlalchemy import create_engine

    return create_engine(normalize_database_url(database_url), pool_pre_ping=True)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a session factory that does not expire objects after commit."""
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@contextmanager
def transaction(factory: sessionmaker[Session]) -> Iterator[ResearchStore]:
    """Commit on success and roll back when the body raises."""
    session = factory()
    try:
        yield ResearchStore(session)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def normalize_database_url(database_url: str) -> str:
    """Use the psycopg driver without changing the database name."""
    if database_url.startswith("postgresql+psycopg://"):
        return database_url
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_url.removeprefix("postgresql://")
    message = "database URL must start with postgresql:// or postgresql+psycopg://"
    raise PersistenceError(message)


def _run_record(row: ResearchRunRow) -> ResearchRunRecord:
    return ResearchRunRecord.model_validate(
        {
            "id": row.id,
            "industry_id": row.industry_id,
            "industry_pack_version": row.industry_pack_version,
            "industry_pack_hash": row.industry_pack_hash,
            "status": row.status,
            "input_payload": dict(row.input_payload),
            "stop_reason": row.stop_reason,
            "error_code": row.error_code,
            "budgets": dict(row.budgets),
            "usage": dict(row.usage),
            "idempotency_key": row.idempotency_key,
            "request_hash": row.request_hash,
            "progress_stage": row.progress_stage,
            "provider_mode": row.provider_mode,
            "created_at": row.created_at,
            "started_at": row.started_at,
            "finished_at": row.finished_at,
        }
    )


def _company_record(row: CompanyRow) -> CompanyRecord:
    return CompanyRecord.model_validate(
        {
            "id": row.id,
            "canonical_name": row.canonical_name,
            "canonical_domain": row.canonical_domain,
            "alternative_names": list(row.alternative_names),
            "alternative_domains": list(row.alternative_domains),
            "parent_company_id": row.parent_company_id,
            "website_url": row.website_url,
            "us_presence": row.us_presence,
            "description": row.description,
            "geographies": list(row.geographies),
            "products_and_services": list(row.products_and_services),
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
    )


def _evidence_record(row: EvidenceRow) -> EvidenceRecord:
    return EvidenceRecord.model_validate(
        {
            "id": row.id,
            "company_id": row.company_id,
            "run_id": row.run_id,
            "url": row.url,
            "registrable_domain": row.registrable_domain,
            "source_type": row.source_type,
            "published_at": row.published_at,
            "retrieved_at": row.retrieved_at,
            "last_verified_at": row.last_verified_at,
            "expires_at": row.expires_at,
            "freshness_policy": row.freshness_policy,
            "content_hash": row.content_hash,
            "excerpt": row.excerpt,
            "http_status": row.http_status,
            "provider": row.provider,
            "byte_length": row.byte_length,
            "content_quality": row.content_quality,
        }
    )


def _claim_record(row: ClaimRow, evidence_ids: list[UUID]) -> ClaimRecord:
    return ClaimRecord.model_validate(
        {
            "id": row.id,
            "company_id": row.company_id,
            "run_id": row.run_id,
            "claim_type": row.claim_type,
            "value": row.value,
            "status": row.status,
            "evidence_ids": evidence_ids,
            "provenance": ProvenanceRecord.model_validate(row.provenance),
        }
    )


def _role_record(row: CompanyRoleRow, evidence_ids: list[UUID]) -> CompanyRoleRecord:
    return CompanyRoleRecord.model_validate(
        {
            "id": row.id,
            "company_id": row.company_id,
            "run_id": row.run_id,
            "role": row.role,
            "status": row.status,
            "evidence_ids": evidence_ids,
            "provenance": ProvenanceRecord.model_validate(row.provenance),
        }
    )


def _signal_record(row: BuyingSignalRow) -> BuyingSignalRecord:
    return BuyingSignalRecord.model_validate(
        {
            "id": row.id,
            "company_id": row.company_id,
            "run_id": row.run_id,
            "signal_type": row.signal_type,
            "directness": row.directness,
            "strength": row.strength,
            "source_date": row.source_date,
            "evidence_id": row.evidence_id,
            "summary": row.summary,
        }
    )
