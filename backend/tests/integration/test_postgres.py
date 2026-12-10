"""PostgreSQL round trips. Skipped unless an isolated test database is configured."""

from __future__ import annotations

import os
import threading
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from tests.integration.conftest import (
    _alembic,
    drop_migration_database,
    migration_database_url,
    recreate_migration_database,
)

from app.persistence.errors import PersistenceError
from app.persistence.records import (
    NewBuyingSignal,
    NewClaim,
    NewCompany,
    NewCompanyRole,
    NewEvidence,
    NewResearchRun,
    NewRunCompany,
    ProvenanceRecord,
)
from app.persistence.store import transaction

pytestmark = pytest.mark.integration

_HASH = "ab" * 32
_RETRIEVED = datetime(2026, 1, 15, tzinfo=UTC)


def _run(industry_id: str = "fixture_industry") -> NewResearchRun:
    return NewResearchRun(
        industry_id=industry_id,
        industry_pack_version=3,
        industry_pack_hash=_HASH,
        input_payload={"country": "US"},
    )


def _provenance() -> ProvenanceRecord:
    return ProvenanceRecord(
        extractor_kind="rule",
        name="fixture",
        version="1",
        schema_version="1",
    )


def _evidence(
    company_id: UUID,
    run_id: UUID,
    url: str,
    source: str = "page_extract",
) -> NewEvidence:
    return NewEvidence(
        company_id=company_id,
        run_id=run_id,
        url=url,
        registrable_domain="buyer.example",
        source_type=source,  # type: ignore[arg-type]
        retrieved_at=_RETRIEVED,
        freshness_policy="reverify_after_14_days",
        excerpt="Example buyer catalog for offline persistence.",
        provider="fake_fetch",
        byte_length=42,
    )


def test_migration_downgrades_and_upgrades_on_a_clean_database(database_url: str) -> None:
    target = migration_database_url(database_url)
    recreate_migration_database(database_url)
    try:
        _alembic(target, "upgrade")
        engine_url = os.environ.get("BUYERSCOUT_DATABASE_URL")
        assert engine_url is None
        from app.persistence.store import build_engine

        engine = build_engine(target)
        try:
            names = set(inspect(engine).get_table_names())
            assert "research_runs" in names
            assert "companies" in names
            assert "evidence" in names
            assert "claims" in names
            with engine.connect() as connection:
                columns = {
                    column["name"] for column in inspect(connection).get_columns("research_runs")
                }
            assert {
                "industry_pack_version",
                "industry_pack_hash",
                "status",
                "idempotency_key",
                "request_hash",
                "progress_stage",
            } <= columns
        finally:
            engine.dispose()
        _alembic(target, "downgrade")
        engine = build_engine(target)
        try:
            assert "research_runs" not in set(inspect(engine).get_table_names())
        finally:
            engine.dispose()
        _alembic(target, "upgrade")
        engine = build_engine(target)
        try:
            assert "buying_signals" in set(inspect(engine).get_table_names())
        finally:
            engine.dispose()
    finally:
        drop_migration_database(database_url)


def test_company_evidence_and_claim_round_trip(store_factory: object) -> None:
    factory = _factory(store_factory)
    with transaction(factory) as store:
        run = store.create_run(_run())
        company = store.create_company(
            NewCompany(
                canonical_name="Example Buyer",
                canonical_domain="Buyer.Example",
                website_url="https://buyer.example/catalog",
                us_presence="verified",
            )
        )
        evidence = store.add_evidence(
            _evidence(company.id, run.id, "https://buyer.example/catalog")
        )
        claim = store.add_claim(
            NewClaim(
                company_id=company.id,
                run_id=run.id,
                claim_type="business_description",
                value="Sells appliances",
                status="verified",
                evidence_ids=[evidence.id],
                provenance=_provenance(),
            )
        )
        stored_run = store.get_run(run.id)
        stored_company = store.get_company(company.id)

    assert stored_run is not None
    assert stored_run.industry_pack_version == 3
    assert stored_run.industry_pack_hash == _HASH
    assert stored_run.created_at.tzinfo is not None
    assert stored_company is not None
    assert stored_company.id == company.id
    assert stored_company.canonical_domain == "buyer.example"
    assert claim.evidence_ids == [evidence.id]
    assert evidence.retrieved_at == _RETRIEVED
    assert evidence.expires_at is None

    with transaction(factory) as store:
        assert store.list_evidence(run_id=run.id, company_id=company.id)[0].id == evidence.id
        assert store.list_claims(run_id=run.id, company_id=company.id)[0].status == "verified"


def test_multiple_evidence_roles_and_run_isolation(store_factory: object) -> None:
    factory = _factory(store_factory)
    with transaction(factory) as store:
        first = store.create_run(_run())
        second = store.create_run(_run("other_industry"))
        company = store.create_company(NewCompany(canonical_name="Shared Identity"))
        other = store.create_company(NewCompany(canonical_name="Also Unnamed"))
        page = store.add_evidence(_evidence(company.id, first.id, "https://buyer.example/one"))
        notice = store.add_evidence(
            _evidence(
                company.id,
                first.id,
                "https://sam.example/notice/1",
                "procurement_notice",
            )
        )
        store.add_evidence(_evidence(company.id, second.id, "https://buyer.example/other"))
        roles = store.add_roles(
            [
                NewCompanyRole(
                    company_id=company.id,
                    run_id=first.id,
                    role="distributor",
                    status="verified",
                    evidence_ids=[page.id],
                    provenance=_provenance(),
                ),
                NewCompanyRole(
                    company_id=company.id,
                    run_id=first.id,
                    role="importer",
                    status="inferred",
                    evidence_ids=[notice.id],
                    provenance=_provenance(),
                ),
            ]
        )
        signal = store.add_buying_signal(
            NewBuyingSignal(
                company_id=company.id,
                run_id=first.id,
                signal_type="procurement_opportunity",
                directness="direct",
                strength="high",
                source_date=date(2026, 1, 2),
                evidence_id=notice.id,
                summary="Open solicitation.",
            )
        )
        view = store.save_run_company(
            NewRunCompany(
                run_id=first.id,
                company_id=company.id,
                qualification="unqualified",
                score_earned=12,
                score_applicable=85,
                component_scores={"product_relevance": 10},
            )
        )
        first_evidence = store.list_evidence(run_id=first.id, company_id=company.id)
        second_evidence = store.list_evidence(run_id=second.id, company_id=company.id)
        first_roles = store.list_roles(run_id=first.id, company_id=company.id)
        second_roles = store.list_roles(run_id=second.id, company_id=company.id)

    assert company.id != other.id
    assert {item.url for item in first_evidence} == {
        "https://buyer.example/one",
        "https://sam.example/notice/1",
    }
    assert [item.url for item in second_evidence] == ["https://buyer.example/other"]
    assert [item.role for item in roles] == ["distributor", "importer"]
    assert [item.role for item in first_roles] == ["distributor", "importer"]
    assert second_roles == []
    assert signal.directness == "direct"
    assert view.score_earned == 12
    assert view.score_applicable == 85
    assert view.component_scores["product_relevance"] == 10
    with transaction(factory) as store:
        assert store.list_buying_signals(run_id=second.id, company_id=company.id) == []


def test_referential_integrity_and_unique_constraints(
    store_factory: object,
    engine: object,
) -> None:
    factory = _factory(store_factory)
    with transaction(factory) as store:
        run = store.create_run(_run())
        company = store.create_company(
            NewCompany(canonical_name="Example Buyer", canonical_domain="buyer.example")
        )
        evidence = store.add_evidence(
            _evidence(company.id, run.id, "https://buyer.example/catalog")
        )
        store.add_roles(
            [
                NewCompanyRole(
                    company_id=company.id,
                    run_id=run.id,
                    role="distributor",
                    status="verified",
                    evidence_ids=[evidence.id],
                    provenance=_provenance(),
                )
            ]
        )

    with pytest.raises(PersistenceError, match="different company or run"):
        with transaction(factory) as store:
            other = store.create_run(_run())
            store.add_claim(
                NewClaim(
                    company_id=company.id,
                    run_id=other.id,
                    claim_type="website",
                    value="https://buyer.example",
                    status="verified",
                    evidence_ids=[evidence.id],
                    provenance=_provenance(),
                )
            )

    with pytest.raises(PersistenceError, match="search snippet"):
        with transaction(factory) as store:
            snippet = store.add_evidence(
                _evidence(company.id, run.id, "https://buyer.example/snippet", "search_snippet")
            )
            store.add_claim(
                NewClaim(
                    company_id=company.id,
                    run_id=run.id,
                    claim_type="legal_name",
                    value="Example Buyer",
                    status="verified",
                    evidence_ids=[snippet.id],
                    provenance=_provenance(),
                )
            )

    with pytest.raises(IntegrityError):
        with transaction(factory) as store:
            store.create_company(
                NewCompany(canonical_name="Duplicate Domain", canonical_domain="buyer.example")
            )

    with pytest.raises(IntegrityError):
        with transaction(factory) as store:
            store.add_roles(
                [
                    NewCompanyRole(
                        company_id=company.id,
                        run_id=run.id,
                        role="distributor",
                        status="inferred",
                        evidence_ids=[evidence.id],
                        provenance=_provenance(),
                    )
                ]
            )

    database = _engine(engine)
    with pytest.raises(IntegrityError):
        with database.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO research_runs (id, industry_id, industry_pack_version, "
                    "industry_pack_hash, status, input_payload, budgets, usage, created_at) "
                    "VALUES (:id, 'fixture_industry', 1, :hash, 'not-a-status', "
                    "'{}'::jsonb, '{}'::jsonb, '{}'::jsonb, NOW())"
                ),
                {"id": uuid4(), "hash": _HASH},
            )


def test_transaction_rolls_back_after_a_failure(store_factory: object) -> None:
    factory = _factory(store_factory)
    run_id = uuid4()
    with pytest.raises(RuntimeError, match="fail the write"):
        with transaction(factory) as store:
            created = store.create_run(_run())
            run_id = created.id
            store.create_company(NewCompany(canonical_name="Rolled Back"))
            message = "fail the write"
            raise RuntimeError(message)
    with transaction(factory) as store:
        assert store.get_run(run_id) is None


def test_role_and_signal_evidence_cannot_cross_a_run(store_factory: object) -> None:
    factory = _factory(store_factory)
    with transaction(factory) as store:
        first = store.create_run(_run())
        second = store.create_run(_run())
        company = store.create_company(NewCompany(canonical_name="Bounded Buyer"))
        evidence = store.add_evidence(
            _evidence(company.id, first.id, "https://buyer.example/catalog")
        )
    role = NewCompanyRole(
        company_id=company.id,
        run_id=second.id,
        role="importer",
        status="verified",
        evidence_ids=[evidence.id],
        provenance=_provenance(),
    )
    signal = NewBuyingSignal(
        company_id=company.id,
        run_id=second.id,
        signal_type="new_facility",
        directness="indirect",
        strength="low",
        source_date=date(2026, 1, 2),
        evidence_id=evidence.id,
        summary="A facility page from another run.",
    )
    with pytest.raises(PersistenceError, match="different company or run"):
        with transaction(factory) as store:
            store.add_roles([role])
    with pytest.raises(PersistenceError, match="different company or run"):
        with transaction(factory) as store:
            store.add_buying_signal(signal)


def test_concurrent_company_creation_keeps_one_canonical_domain(store_factory: object) -> None:
    factory = _factory(store_factory)
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def attempt() -> None:
        barrier.wait()
        try:
            with transaction(factory) as store:
                store.create_company(
                    NewCompany(canonical_name="Race Buyer", canonical_domain="race.example")
                )
        except IntegrityError:
            outcomes.append("rejected")
        else:
            outcomes.append("created")

    workers = [threading.Thread(target=attempt) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()

    assert sorted(outcomes) == ["created", "rejected"]
    with transaction(factory) as store:
        kept = store.create_company(NewCompany(canonical_name="Different", canonical_domain=None))
        assert kept.id is not None


def test_historical_identity_migration_preserves_scores_and_outcomes(database_url: str) -> None:
    """Rows confirmed without a supporting page become legacy_unknown.

    The first live run stored search titles after failed fetches. This migration
    corrects that label. It does not rewrite scores, evidence, qualification, or
    the run outcome. A page excerpt that contains the canonical name stays confirmed.
    """
    target = migration_database_url(database_url)
    recreate_migration_database(database_url)
    try:
        _upgrade_to(target, "0004_discovery_reliability")
        from app.persistence.store import build_engine, build_session_factory

        engine = build_engine(target)
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE run_companies DROP CONSTRAINT IF EXISTS "
                        "ck_run_companies_identity_status"
                    )
                )
                connection.execute(
                    text(
                        "ALTER TABLE run_companies ADD CONSTRAINT ck_run_companies_identity_status "
                        "CHECK (identity_status IN ('provisional', 'confirmed'))"
                    )
                )
                connection.execute(
                    text(
                        "ALTER TABLE run_companies "
                        "ALTER COLUMN identity_status SET DEFAULT 'confirmed'"
                    )
                )
        finally:
            engine.dispose()
        factory = build_session_factory(build_engine(target))
        with transaction(factory) as store:
            run = store.create_run(_run())
            finished = store.finish_run(
                run.id,
                status="completed_partial",
                stop_reason="iterations_exhausted",
                error_code=None,
                usage={"search": 1},
            )
            titled = store.create_company(
                NewCompany(
                    canonical_name="US Household Dishwasher Imports",
                    canonical_domain="reports.example",
                )
            )
            paged = store.create_company(
                NewCompany(
                    canonical_name="Harbor Appliance Imports",
                    canonical_domain="harbor.example",
                )
            )
            unresolved = store.create_company(
                NewCompany(
                    canonical_name="unresolved.example",
                    canonical_domain="unresolved.example",
                )
            )
            snippet = _evidence(
                titled.id,
                run.id,
                "https://reports.example/imports",
                "search_snippet",
            )
            snippet = snippet.model_copy(
                update={"excerpt": "US Household Dishwasher Imports title from search."}
            )
            page = _evidence(paged.id, run.id, "https://harbor.example/catalog")
            page = page.model_copy(
                update={"excerpt": "Harbor Appliance Imports sells residential dishwashers."}
            )
            store.add_evidence(snippet)
            store.add_evidence(page)
            store.save_run_company(
                NewRunCompany(
                    run_id=run.id,
                    company_id=titled.id,
                    qualification="unqualified",
                    score_earned=0,
                    score_applicable=85,
                    component_scores={"product_relevance": 0},
                    explanation="earned=0",
                    identity_status="confirmed",
                )
            )
            store.save_run_company(
                NewRunCompany(
                    run_id=run.id,
                    company_id=paged.id,
                    qualification="qualified",
                    score_earned=70,
                    score_applicable=85,
                    component_scores={"product_relevance": 25},
                    explanation="earned=70",
                    identity_status="confirmed",
                )
            )
            store.save_run_company(
                NewRunCompany(
                    run_id=run.id,
                    company_id=unresolved.id,
                    qualification="unqualified",
                    score_earned=0,
                    score_applicable=85,
                    explanation="provisional",
                    identity_status="provisional",
                )
            )
        _upgrade_to(target, "head")
        engine = build_engine(target)
        try:
            with engine.connect() as connection:
                rows = connection.execute(
                    text(
                        """
                        SELECT c.canonical_name, rc.identity_status, rc.qualification,
                               rc.score_earned, rc.score_applicable, rc.explanation,
                               r.status, r.stop_reason, e.source_type, e.excerpt
                        FROM run_companies AS rc
                        JOIN companies AS c ON c.id = rc.company_id
                        JOIN research_runs AS r ON r.id = rc.run_id
                        LEFT JOIN evidence AS e
                          ON e.run_id = rc.run_id AND e.company_id = rc.company_id
                        ORDER BY c.canonical_name
                        """
                    )
                ).all()
        finally:
            engine.dispose()
        by_name = {row.canonical_name: row for row in rows}
        titled_row = by_name["US Household Dishwasher Imports"]
        paged_row = by_name["Harbor Appliance Imports"]
        unresolved_row = by_name["unresolved.example"]
        assert titled_row.identity_status == "legacy_unknown"
        assert titled_row.qualification == "unqualified"
        assert titled_row.score_earned == 0
        assert titled_row.score_applicable == 85
        assert titled_row.explanation == "earned=0"
        assert titled_row.status == "completed_partial"
        assert titled_row.stop_reason == "iterations_exhausted"
        assert titled_row.source_type == "search_snippet"
        assert titled_row.excerpt == "US Household Dishwasher Imports title from search."
        assert paged_row.identity_status == "confirmed"
        assert paged_row.qualification == "qualified"
        assert paged_row.score_earned == 70
        assert paged_row.explanation == "earned=70"
        assert unresolved_row.identity_status == "provisional"
        assert finished.status == "completed_partial"
    finally:
        drop_migration_database(database_url)


def test_unprocessed_migration_preserves_scored_rows(database_url: str) -> None:
    """An old scored row keeps its points when content columns are added."""
    target = migration_database_url(database_url)
    recreate_migration_database(database_url)
    try:
        _upgrade_to(target, "0005_historical_identity")
        from app.persistence.store import build_engine

        engine = build_engine(target)
        run_id = uuid4()
        company_id = uuid4()
        evidence_id = uuid4()
        excerpt = "We collect cookies to remember this browser."
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE run_companies DROP CONSTRAINT IF EXISTS ck_run_companies_score"
                    )
                )
                connection.execute(
                    text(
                        "ALTER TABLE run_companies DROP CONSTRAINT IF EXISTS "
                        "ck_run_companies_qualification"
                    )
                )
                connection.execute(
                    text(
                        "ALTER TABLE run_companies DROP CONSTRAINT IF EXISTS "
                        "ck_run_companies_processing_status"
                    )
                )
                connection.execute(
                    text(
                        "ALTER TABLE run_companies DROP CONSTRAINT IF EXISTS "
                        "ck_run_companies_content_quality"
                    )
                )
                connection.execute(
                    text(
                        "ALTER TABLE evidence DROP CONSTRAINT IF EXISTS ck_evidence_content_quality"
                    )
                )
                connection.execute(
                    text("ALTER TABLE run_companies DROP COLUMN IF EXISTS processing_status")
                )
                connection.execute(
                    text("ALTER TABLE run_companies DROP COLUMN IF EXISTS content_quality")
                )
                connection.execute(
                    text("ALTER TABLE run_companies DROP COLUMN IF EXISTS extraction_outcome")
                )
                connection.execute(
                    text("ALTER TABLE evidence DROP COLUMN IF EXISTS content_quality")
                )
                connection.execute(
                    text(
                        "ALTER TABLE run_companies ADD CONSTRAINT ck_run_companies_qualification "
                        "CHECK (qualification IN ('qualified', 'unqualified', 'rejected'))"
                    )
                )
                connection.execute(
                    text(
                        "ALTER TABLE run_companies ADD CONSTRAINT ck_run_companies_score "
                        "CHECK (score_earned >= 0 AND score_applicable >= 0 "
                        "AND score_earned <= score_applicable)"
                    )
                )
                connection.execute(
                    text("ALTER TABLE run_companies ALTER COLUMN score_earned SET NOT NULL")
                )
                connection.execute(
                    text("ALTER TABLE run_companies ALTER COLUMN score_applicable SET NOT NULL")
                )
                connection.execute(
                    text(
                        "INSERT INTO research_runs (id, industry_id, industry_pack_version, "
                        "industry_pack_hash, status, input_payload, budgets, usage, created_at, "
                        "provider_mode) VALUES (:id, 'home_appliances', 2, :hash, "
                        "'completed_partial', '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, NOW(), 'live')"
                    ),
                    {"id": run_id, "hash": _HASH},
                )
                connection.execute(
                    text(
                        "INSERT INTO companies (id, canonical_name, alternative_names, "
                        "alternative_domains, geographies, products_and_services, created_at, "
                        "updated_at) VALUES (:id, 'historical.example', ARRAY[]::text[], "
                        "ARRAY[]::text[], '[]'::jsonb, '[]'::jsonb, NOW(), NOW())"
                    ),
                    {"id": company_id},
                )
                connection.execute(
                    text(
                        "INSERT INTO run_companies (run_id, company_id, qualification, "
                        "score_earned, score_applicable, component_scores, explanation, "
                        "product_relevance_summary, identity_status) VALUES (:run_id, "
                        ":company_id, 'unqualified', 4, 85, '{\"evidence_quality\": 4}'::jsonb, "
                        "'historical score', 'historical', 'provisional')"
                    ),
                    {"run_id": run_id, "company_id": company_id},
                )
                connection.execute(
                    text(
                        "INSERT INTO evidence (id, company_id, run_id, url, registrable_domain, "
                        "source_type, retrieved_at, freshness_policy, excerpt, provider) "
                        "VALUES (:id, :company_id, :run_id, 'https://historical.example/page', "
                        "'historical.example', 'page_extract', NOW(), 'reverify_after_14_days', "
                        ":excerpt, 'direct_fetch')"
                    ),
                    {
                        "id": evidence_id,
                        "company_id": company_id,
                        "run_id": run_id,
                        "excerpt": excerpt,
                    },
                )
        finally:
            engine.dispose()
        _upgrade_to(target, "head")
        engine = build_engine(target)
        try:
            with engine.connect() as connection:
                row = connection.execute(
                    text(
                        "SELECT score_earned, score_applicable, qualification, processing_status, "
                        "explanation FROM run_companies WHERE run_id = :id"
                    ),
                    {"id": run_id},
                ).one()
                evidence = connection.execute(
                    text("SELECT excerpt, content_quality FROM evidence WHERE id = :id"),
                    {"id": evidence_id},
                ).one()
                run = connection.execute(
                    text("SELECT status, stop_reason FROM research_runs WHERE id = :id"),
                    {"id": run_id},
                ).one()
        finally:
            engine.dispose()
        assert row.score_earned == 4
        assert row.score_applicable == 85
        assert row.qualification == "unqualified"
        assert row.processing_status == "scored"
        assert row.explanation == "historical score"
        assert evidence.excerpt == excerpt
        assert evidence.content_quality == "unassessed"
        assert run.status == "completed_partial"
        assert run.stop_reason is None
    finally:
        drop_migration_database(database_url)


def _upgrade_to(url: str, revision: str) -> None:
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    previous = os.environ.get("BUYERSCOUT_DATABASE_URL")
    os.environ["BUYERSCOUT_DATABASE_URL"] = url
    try:
        config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        command.upgrade(config, revision)
    finally:
        if previous is None:
            os.environ.pop("BUYERSCOUT_DATABASE_URL", None)
        else:
            os.environ["BUYERSCOUT_DATABASE_URL"] = previous


def _factory(value: object) -> object:
    if not callable(value):
        message = "store factory is missing"
        raise TypeError(message)
    return value


def _engine(value: object) -> object:
    begin = getattr(value, "begin", None)
    if not callable(begin):
        message = "engine is missing"
        raise TypeError(message)
    return value
