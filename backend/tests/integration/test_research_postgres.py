"""The offline research workflow persisted through the Phase 4 repository."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import sessionmaker
from tests.network_guard import block_network as _block_network
from tests.test_research_workflow import (
    NOW,
    PAGES,
    ScriptedFetch,
    ScriptedSearch,
    _batches,
    _product,
)

from app.core.config import Settings
from app.industry.loader import default_industry_pack_dir, load_industry_pack
from app.persistence.store import transaction
from app.providers.budget import BudgetLimits
from app.providers.registry import build_providers
from app.workflow.research import DatabaseSessions, run_research


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch, "research persistence opened a network socket")


@pytest.mark.asyncio
async def test_golden_fixture_round_trips_through_postgres(store_factory: object) -> None:
    if not isinstance(store_factory, sessionmaker):
        message = "store factory is missing"
        raise TypeError(message)
    search = ScriptedSearch(_batches())
    limits = BudgetLimits(target_qualified=2)
    registry = build_providers(
        Settings(),
        search=search,
        fetch=ScriptedFetch(PAGES),
        limits=limits,
    )
    provider_run = registry.open_run("postgres-golden", limits=limits)
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    outcome = await run_research(
        product=_product(),
        pack=pack,
        run=provider_run,
        sessions=DatabaseSessions(store_factory),
        now=NOW,
    )

    with transaction(store_factory) as store:
        stored = store.get_run(outcome.run_id)
        companies = store.list_run_companies(outcome.run_id)
        queries = store.list_search_queries(outcome.run_id)

    assert stored is not None
    assert stored.status == "completed"
    assert stored.stop_reason == "target_met"
    assert stored.industry_pack_version == pack.version
    assert stored.industry_pack_hash == pack.content_hash
    assert len(companies) == 6
    assert len(queries) == 2
    assert [(item.domain, item.earned, item.applicable) for item in outcome.qualified] == [
        ("importer.example", 68, 85),
        ("multi.example", 58, 85),
    ]
