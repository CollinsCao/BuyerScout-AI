"""In-memory research store for the offline evaluation harness.

This store records the rows the workflow persists. It does not open a database
connection and it does not read gold labels.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID, uuid4

from app.persistence.records import (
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
    ResearchRunRecord,
    RunCompanyRecord,
    assert_verified_evidence,
)


class EvaluationStore:
    """One commit per transaction, with rollback when the body raises."""

    def __init__(self, now: datetime) -> None:
        self.now = now
        self.runs: dict[UUID, ResearchRunRecord] = {}
        self.companies: dict[UUID, CompanyRecord] = {}
        self.evidence: list[EvidenceRecord] = []
        self.claims: list[ClaimRecord] = []
        self.roles: list[CompanyRoleRecord] = []
        self.signals: list[NewBuyingSignal] = []
        self.run_companies: list[RunCompanyRecord] = []

    @contextmanager
    def transaction(self) -> Iterator[EvaluationStore]:
        snapshot = (
            dict(self.runs),
            dict(self.companies),
            list(self.evidence),
            list(self.claims),
            list(self.roles),
            list(self.signals),
            list(self.run_companies),
        )
        try:
            yield self
        except Exception:
            (
                self.runs,
                self.companies,
                self.evidence,
                self.claims,
                self.roles,
                self.signals,
                self.run_companies,
            ) = snapshot
            raise

    def create_run(self, draft: NewResearchRun) -> ResearchRunRecord:
        record = ResearchRunRecord(id=uuid4(), created_at=self.now, **draft.model_dump())
        self.runs[record.id] = record
        return record

    def get_run(self, run_id: UUID) -> ResearchRunRecord | None:
        return self.runs.get(run_id)

    def finish_run(
        self,
        run_id: UUID,
        *,
        status: str,
        stop_reason: str,
        error_code: str | None = None,
        usage: dict[str, int] | None = None,
    ) -> ResearchRunRecord:
        current = self.runs[run_id]
        if current.status in {"completed", "completed_partial", "failed", "cancelled"}:
            return current
        updated = current.model_copy(
            update={
                "status": status,
                "stop_reason": stop_reason,
                "error_code": error_code,
                "usage": usage or current.usage,
                "started_at": current.created_at,
                "finished_at": self.now,
            }
        )
        self.runs[run_id] = updated
        return updated

    def save_product_profile(self, **_payload: object) -> None:
        return None

    def save_icp(self, **_payload: object) -> None:
        return None

    def add_search_query(
        self,
        *,
        run_id: UUID,
        iteration: int,
        query_text: str,
        intent: str = "role_search",
        rationale: str = "",
    ) -> UUID:
        del run_id, iteration, query_text, intent, rationale
        return uuid4()

    def add_checkpoint(self, **_payload: object) -> None:
        return None

    def add_discovery_record(self, **_payload: object) -> None:
        return None

    def set_discovery_lead(self, **_payload: object) -> None:
        return None

    def add_fetch_attempt(self, **_payload: object) -> None:
        return None

    def add_search_result(self, *, url: str, **_payload: object) -> None:
        del url

    def find_company_by_domain(self, domain: str) -> CompanyRecord | None:
        for company in self.companies.values():
            if company.canonical_domain == domain:
                return company
        return None

    def create_company(self, draft: NewCompany) -> CompanyRecord:
        record = CompanyRecord(
            id=uuid4(),
            created_at=self.now,
            updated_at=self.now,
            **draft.model_dump(),
        )
        self.companies[record.id] = record
        return record

    def add_evidence(self, draft: NewEvidence) -> EvidenceRecord:
        record = EvidenceRecord(id=uuid4(), **draft.model_dump())
        self.evidence.append(record)
        return record

    def add_claim(self, draft: NewClaim) -> ClaimRecord:
        sources = [
            str(item.source_type) for item in self.evidence if item.id in draft.evidence_ids
        ]
        assert_verified_evidence(draft.status, sources)
        record = ClaimRecord(id=uuid4(), **draft.model_dump())
        self.claims.append(record)
        return record

    def add_roles(self, drafts: list[NewCompanyRole]) -> list[CompanyRoleRecord]:
        stored = [CompanyRoleRecord(id=uuid4(), **draft.model_dump()) for draft in drafts]
        self.roles.extend(stored)
        return stored

    def add_buying_signal(self, draft: NewBuyingSignal) -> NewBuyingSignal:
        self.signals.append(draft)
        return draft

    def save_run_company(self, draft: NewRunCompany) -> RunCompanyRecord:
        record = RunCompanyRecord(**draft.model_dump())
        self.run_companies.append(record)
        return record
