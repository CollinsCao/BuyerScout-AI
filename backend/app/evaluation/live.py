"""Optional live evaluation. CI must not call this module.

The command refuses to start unless live mode is on and the operator sets
BUYERSCOUT_EVALUATION_LIVE_APPROVED=yes. It does not read fixture provider
responses and it does not seed candidate buyers from the gold dataset.
Recall on the resulting report is null with reason open_world.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from app.core.config import Settings
from app.domain.contracts import GeographicConstraint, ProductInput
from app.evaluation.metrics import (
    CitationView,
    ClaimPrediction,
    CompanyPrediction,
    GoldView,
    RolePrediction,
    RunView,
    SignalPrediction,
)
from app.evaluation.report import build_report, write_report
from app.evaluation.schema import UsageValue
from app.industry.loader import default_industry_pack_dir, load_industry_pack
from app.persistence.store import ResearchStore
from app.providers.registry import ProviderRun

_APPROVAL = "yes"
_DEFAULT_DESCRIPTION = "Residential dishwashers for export to the United States."


def refusal_reason(live_mode: bool, approval: str) -> str | None:
    """Return a refusal, or None when the operator explicitly approved a live run."""
    if not live_mode:
        return "live evaluation refused because live mode is off"
    if approval != _APPROVAL:
        return "live evaluation refused without BUYERSCOUT_EVALUATION_LIVE_APPROVED=yes"
    return None


def main(argv: list[str] | None = None) -> int:
    """Refuse unless live mode and explicit approval are both present."""
    parser = argparse.ArgumentParser(description="Run one approved live evaluation.")
    parser.add_argument("--description", default=_DEFAULT_DESCRIPTION)
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)
    settings = Settings()
    reason = refusal_reason(
        settings.live_mode,
        os.environ.get("BUYERSCOUT_EVALUATION_LIVE_APPROVED", ""),
    )
    if reason is not None:
        print(reason, file=sys.stderr)
        return 2
    return asyncio.run(_approved_main(settings, args.description, args.output))


async def _approved_main(settings: Settings, description: str, output: str) -> int:
    """Run one live research workflow inside the existing smoke budgets.

    Offline tests do not call this function. Fixture pages are not loaded.
    """
    from app.live_smoke import smoke_limits, smoke_policy
    from app.persistence.records import NewResearchRun
    from app.persistence.store import build_engine, build_session_factory
    from app.providers.errors import ProviderError
    from app.providers.registry import build_providers
    from app.workflow.research import DatabaseSessions, run_research

    if settings.database_url is None:
        print("live evaluation refused because the database URL is missing", file=sys.stderr)
        return 2
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    product = operator_product(description)
    limits = smoke_limits()
    engine = build_engine(settings.database_url.get_secret_value())
    sessions = DatabaseSessions(build_session_factory(engine))
    observation: RunView | None = None
    outcome_status = ""
    outcome_id = ""
    try:
        try:
            with sessions.transaction() as store:
                created = store.create_run(
                    NewResearchRun(
                        industry_id=pack.id,
                        industry_pack_version=pack.version,
                        industry_pack_hash=pack.content_hash,
                        status="queued",
                        provider_mode="live",
                        input_payload={
                            "industry_id": product.industry_id,
                            "product_description": product.product_description[:500],
                            "buyer_categories": ",".join(product.buyer_categories),
                        },
                        budgets={
                            key: value
                            for key, value in limits.model_dump().items()
                            if isinstance(value, int)
                        },
                    )
                )
            registry = build_providers(settings, limits=limits, request_policy=smoke_policy())
            provider_run = registry.open_run(str(created.id), limits=limits)
            outcome = await run_research(
                product=product,
                pack=pack,
                run=provider_run,
                sessions=sessions,
                now=datetime.now(UTC),
                existing_run_id=created.id,
            )
            with sessions.transaction() as store:
                observation = observation_from_store(store, outcome.run_id, provider_run)
                outcome_status = outcome.status
                outcome_id = str(outcome.run_id)
        except ProviderError as exc:
            print(f"error_code: {exc.code}", file=sys.stderr)
            return 1
    finally:
        engine.dispose()
    if observation is None:
        print("live evaluation could not read the persisted run", file=sys.stderr)
        return 1
    report = build_report(
        [observation],
        GoldView(buyers=None, roles=None, clusters=None, claims=None, signals=None),
        dataset_id="live_operator_run",
        dataset_version=1,
        industry_pack_id=pack.id,
        pack_hash=pack.content_hash,
        pack_roles=[role.id for role in pack.roles],
        command="uv run python -m app.evaluation.live",
        live=True,
    )
    if output:
        json_path, _markdown_path = write_report(report, Path(output))
        print(f"report_json: {json_path}")
    print("live: true")
    print("recall_reason: open_world")
    print(f"run_id: {outcome_id}")
    return 0 if outcome_status in {"completed", "completed_partial"} else 1


def operator_product(description: str) -> ProductInput:
    """Build the operator request. Gold domains are not added to this text."""
    return ProductInput(
        industry_id="home_appliances",
        product_description=description,
        geography=GeographicConstraint(country="US"),
        buyer_categories=["importer", "distributor", "wholesaler"],
    )


def observation_from_store(
    store: ResearchStore,
    run_id: UUID,
    provider_run: ProviderRun,
) -> RunView | None:
    """Read persisted companies, evidence, and usage. Full page bodies are not stored."""
    record = store.get_run(run_id)
    if record is None or record.started_at is None or record.finished_at is None:
        return None
    companies: list[CompanyPrediction] = []
    claims: list[ClaimPrediction] = []
    citations: list[CitationView] = []
    signals: list[SignalPrediction] = []
    for row in store.list_run_companies(run_id):
        company = store.get_company(row.company_id)
        if company is None:
            continue
        domains = tuple(
            domain for domain in (company.canonical_domain, *company.alternative_domains) if domain
        )
        primary = company.canonical_domain or ""
        evidence = {
            item.id: item for item in store.list_evidence(run_id=run_id, company_id=row.company_id)
        }
        companies.append(
            CompanyPrediction(
                company_id=str(company.id),
                domains=domains,
                qualification=row.qualification,
                score_earned=row.score_earned,
                score_applicable=row.score_applicable,
                roles=tuple(
                    RolePrediction(role_id=item.role, status=item.status)
                    for item in store.list_roles(run_id=run_id, company_id=row.company_id)
                ),
            )
        )
        for claim in store.list_claims(run_id=run_id, company_id=row.company_id):
            claims.append(
                ClaimPrediction(domain=primary, claim_type=claim.claim_type, value=claim.value)
            )
            for evidence_id in claim.evidence_ids:
                source = evidence.get(evidence_id)
                if source is None:
                    continue
                citations.append(
                    CitationView(
                        company_domain=primary,
                        url=source.url,
                        excerpt=source.excerpt,
                        source_type=source.source_type,
                    )
                )
        for signal in store.list_buying_signals(run_id=run_id, company_id=row.company_id):
            source = evidence.get(signal.evidence_id)
            if source is None:
                continue
            signals.append(
                SignalPrediction(
                    directness=signal.directness,
                    signal_type=signal.signal_type,
                    evidence_url=source.url,
                )
            )
    usage = record.usage
    known = "llm_input_tokens" in usage and "llm_output_tokens" in usage
    if not known and provider_run.tokens_known:
        usage = {
            **usage,
            "llm_input_tokens": provider_run.input_tokens,
            "llm_output_tokens": provider_run.output_tokens,
        }
        known = True
    return RunView(
        case_id=str(run_id),
        started_at=record.started_at,
        finished_at=record.finished_at,
        companies=tuple(companies),
        claims=tuple(claims),
        citations=tuple(citations),
        documents={},
        document_domains={},
        signals=tuple(signals),
        usage=UsageValue(
            search_calls=int(usage.get("search", 0)),
            page_fetches=int(usage.get("fetch", 0)),
            llm_calls=int(usage.get("llm", 0)),
            procurement_calls=int(usage.get("procurement", 0)),
            input_tokens=usage.get("llm_input_tokens") if known else None,
            output_tokens=usage.get("llm_output_tokens") if known else None,
            token_reason=None if known else "tokens_not_returned",
        ),
    )


def assert_product_has_no_gold(product: ProductInput, gold_domains: tuple[str, ...]) -> None:
    """The operator description must not be replaced with gold domains."""
    for domain in gold_domains:
        if domain in product.product_description:
            message = "gold domain was copied into the research description"
            raise RuntimeError(message)
