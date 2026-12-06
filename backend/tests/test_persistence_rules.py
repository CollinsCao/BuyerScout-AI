"""Persistence rules that do not open a database."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError
from tests.db_guard import require_isolated_database

from app.persistence.errors import PersistenceError
from app.persistence.records import (
    NewBuyingSignal,
    NewCompany,
    NewResearchRun,
    NewRunCompany,
    ProvenanceRecord,
    assert_verified_evidence,
)


def _provenance() -> ProvenanceRecord:
    return ProvenanceRecord(
        extractor_kind="rule",
        name="fixture",
        version="1",
        schema_version="1",
    )


def test_scores_and_budgets_reject_binary_floats() -> None:
    with pytest.raises(ValidationError):
        NewResearchRun(
            industry_id="home_appliances",
            industry_pack_version=1,
            industry_pack_hash="a" * 64,
            budgets={"pages": 1.5},  # type: ignore[dict-item]
        )
    with pytest.raises(ValidationError):
        NewRunCompany(
            run_id=uuid4(),
            company_id=uuid4(),
            qualification="unqualified",
            score_earned=1.2,  # type: ignore[arg-type]
            score_applicable=10,
        )
    with pytest.raises(ValidationError, match="negative"):
        NewRunCompany(
            run_id=uuid4(),
            company_id=uuid4(),
            qualification="unqualified",
            score_earned=0,
            score_applicable=10,
            component_scores={"product_relevance": -1},
        )
    with pytest.raises(ValidationError, match="applicable maximum"):
        NewRunCompany(
            run_id=uuid4(),
            company_id=uuid4(),
            qualification="unqualified",
            score_earned=11,
            score_applicable=10,
        )


def test_verified_claim_cannot_cite_a_search_snippet() -> None:
    with pytest.raises(PersistenceError, match="search snippet"):
        assert_verified_evidence("verified", ["search_snippet"])
    with pytest.raises(PersistenceError, match="requires evidence"):
        assert_verified_evidence("verified", [])
    assert_verified_evidence("unverified", [])
    assert_verified_evidence("verified", ["page_extract"])


def test_direct_signal_requires_a_source_date() -> None:
    with pytest.raises(ValidationError, match="source date"):
        NewBuyingSignal(
            company_id=uuid4(),
            run_id=uuid4(),
            signal_type="procurement_opportunity",
            directness="direct",
            strength="high",
            evidence_id=uuid4(),
            summary="Published solicitation.",
        )


def test_company_domain_is_not_an_identity_and_is_normalized() -> None:
    company = NewCompany(canonical_name="Example Buyer", canonical_domain="Buyer.Example")
    assert company.canonical_domain == "buyer.example"
    blank = NewCompany(canonical_name="No Domain", canonical_domain=None)
    assert blank.canonical_domain is None


def test_database_guard_rejects_the_developer_database() -> None:
    with pytest.raises(PersistenceError):
        require_isolated_database("postgresql://buyerscout:buyerscout@127.0.0.1:5432/buyerscout")
    with pytest.raises(PersistenceError):
        require_isolated_database(
            "postgresql://buyerscout:buyerscout@example.com:5432/buyerscout_test"
        )
    accepted = require_isolated_database(
        "postgresql+psycopg://buyerscout:buyerscout@127.0.0.1:5432/buyerscout_test"
    )
    assert accepted.endswith("/buyerscout_test")
