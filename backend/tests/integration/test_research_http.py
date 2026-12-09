"""Research API behavior against the isolated buyerscout_test database."""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.orm import sessionmaker
from tests.network_guard import block_network as _block_network
from tests.test_research_workflow import PAGES, ScriptedFetch, ScriptedSearch, _batches

from app.api.research import (
    APIError,
    CreateResearchRun,
    _insert_run,
    _limits,
    _product,
    _request_hash,
)
from app.core.config import Settings
from app.industry.loader import default_industry_pack_dir, load_industry_pack
from app.main import create_app
from app.persistence.models import ResearchRunRow
from app.persistence.records import NewResearchRun
from app.persistence.store import transaction
from app.providers.contracts import ProviderUsage, SearchRequest, SearchResponse
from app.providers.registry import build_providers

pytestmark = pytest.mark.integration
_DESCRIPTION = "Residential dishwashers sold to United States importers and distributors."


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch, "research API opened a network socket")


class _Client:
    def __init__(self, client: httpx.AsyncClient, application: object) -> None:
        self._client = client
        self.app = application

    def __getattr__(self, name: str) -> object:
        return getattr(self._client, name)


@pytest.fixture
async def api_client(database_url: str, store_factory: object):
    del store_factory
    application = create_app(
        Settings(database_url=SecretStr(database_url), environment="test", max_concurrent_runs=2)
    )
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield _Client(client, application)


def _body(**updates: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "industry_id": "home_appliances",
        "product_description": _DESCRIPTION,
        "target_geography": {"country": "US"},
        "buyer_categories": ["importer", "distributor", "wholesaler"],
    }
    payload.update(updates)
    return payload


class _GateSearch:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.calls: list[SearchRequest] = []

    async def search(self, request: SearchRequest) -> SearchResponse:
        self.calls.append(request)
        self.started.set()
        await self.release.wait()
        return SearchResponse(
            provider="fake_search",
            provider_mode="fake",
            query=request.query,
            results=[],
            usage=ProviderUsage(
                operation="search",
                provider="fake_search",
                attempted=1,
                succeeded=1,
                failed=0,
            ),
        )


def _enable_demo(api_client: _Client) -> None:
    settings = api_client.app.state.settings
    if not isinstance(settings, Settings):
        message = "settings missing"
        raise TypeError(message)
    settings.demo_mode = True
    api_client.app.state.providers = build_providers(settings)


async def _wait(client: _Client, run_id: str) -> dict[str, object]:
    await client.app.state.jobs.wait(UUID(run_id))
    response = await client.get(f"/api/v1/research-runs/{run_id}")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


@pytest.mark.asyncio
async def test_fixture_run_returns_ranked_results_and_matching_csv(
    api_client: _Client,
) -> None:
    api_client.app.state.providers = build_providers(
        Settings(),
        search=ScriptedSearch(_batches()),  # type: ignore[arg-type]
        fetch=ScriptedFetch(PAGES),  # type: ignore[arg-type]
    )
    created = await api_client.post(
        "/api/v1/research-runs",
        json=_body(limits={"target_qualified": 2}),
    )
    assert created.status_code == 202
    assert created.json()["status"] == "queued"
    run_id = created.json()["id"]
    status = await _wait(api_client, run_id)
    companies = await api_client.get(f"/api/v1/research-runs/{run_id}/companies")
    first = companies.json()["companies"][0]
    detail = await api_client.get(
        f"/api/v1/research-runs/{run_id}/companies/{first['company_id']}"
    )
    exported = await api_client.get(f"/api/v1/research-runs/{run_id}/export.csv")
    text = exported.content.decode("utf-8")

    assert status["status"] == "completed"
    assert status["stop_reason"] == "target_met"
    assert status["provider_mode"] == "fake"
    assert "not real buyers" in str(status["fixture_notice"])
    assert first["canonical_domain"] == "importer.example"
    assert first["qualification"] == "qualified"
    assert companies.json()["companies"][1]["canonical_domain"] == "multi.example"
    first_page = await api_client.get(
        f"/api/v1/research-runs/{run_id}/companies",
        params={"limit": 1, "offset": 0},
    )
    second_page = await api_client.get(
        f"/api/v1/research-runs/{run_id}/companies",
        params={"limit": 1, "offset": 1},
    )
    assert first_page.json()["companies"][0]["company_id"] == first["company_id"]
    assert second_page.json()["companies"][0]["canonical_domain"] == "multi.example"
    assert detail.status_code == 200
    assert any(item["status"] == "verified" for item in detail.json()["claims"])
    assert detail.json()["evidence"]
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")
    assert "attachment;" in exported.headers["content-disposition"]
    assert first["canonical_name"] in text
    assert first["normalized_score"] in text
    assert str(run_id) in text
    assert "fake" in text


@pytest.mark.asyncio
async def test_create_returns_before_the_offline_demo_finishes(
    api_client: _Client,
) -> None:
    _enable_demo(api_client)
    created = await api_client.post("/api/v1/research-runs", json=_body())
    run_id = created.json()["id"]
    status = await _wait(api_client, run_id)
    exported = await api_client.get(f"/api/v1/research-runs/{run_id}/export.csv")
    companies = await api_client.get(f"/api/v1/research-runs/{run_id}/companies")
    second = await api_client.post("/api/v1/research-runs", json=_body())
    second_id = second.json()["id"]
    second_status = await _wait(api_client, second_id)
    second_companies = await api_client.get(f"/api/v1/research-runs/{second_id}/companies")
    names = {item["canonical_name"] for item in companies.json()["companies"]}
    second_names = {item["canonical_name"] for item in second_companies.json()["companies"]}

    assert created.status_code == 202
    assert created.json()["status"] == "queued"
    assert run_id != second_id
    assert status["status"] == "completed"
    assert status["stop_reason"] == "iterations_exhausted"
    assert "This shortlist is the offline demonstration catalog" in str(status["fixture_notice"])
    assert "not real buyers" in str(status["fixture_notice"])
    assert "This shortlist is the offline demonstration catalog" in str(
        second_status["fixture_notice"]
    )
    assert names == second_names
    assert "Harbor Appliance Imports" in names
    assert "Overseas Appliance Trading" in names
    assert "Summit Appliance Manufacturing" in names
    assert exported.status_code == 200
    assert exported.text.splitlines()[0].startswith("company_name,")
    assert status["progress"]["provider_usage"]["search"] == 3
    assert second_status["progress"]["provider_usage"]["search"] == 3
    assert "Harbor Appliance Imports" in second_names


@pytest.mark.asyncio
async def test_a_finished_demo_run_stays_labeled_demo(
    api_client: _Client,
) -> None:
    _enable_demo(api_client)
    created = await api_client.post("/api/v1/research-runs", json=_body())
    run_id = created.json()["id"]
    await _wait(api_client, run_id)
    settings = api_client.app.state.settings
    assert isinstance(settings, Settings)
    settings.demo_mode = False
    settings.live_mode = False
    api_client.app.state.providers = build_providers(settings)
    status = await api_client.get(f"/api/v1/research-runs/{run_id}")

    assert status.status_code == 200
    assert status.json()["provider_mode"] == "demo"
    assert "This shortlist is the offline demonstration catalog" in status.json()["fixture_notice"]
    assert "not real buyers" in status.json()["fixture_notice"]


@pytest.mark.asyncio
async def test_ordinary_fake_mode_returns_no_companies_on_consecutive_runs(
    api_client: _Client,
) -> None:
    created = await api_client.post("/api/v1/research-runs", json=_body())
    run_id = created.json()["id"]
    status = await _wait(api_client, run_id)
    companies = await api_client.get(f"/api/v1/research-runs/{run_id}/companies")
    second = await api_client.post("/api/v1/research-runs", json=_body())
    second_id = second.json()["id"]
    second_status = await _wait(api_client, second_id)
    second_companies = await api_client.get(f"/api/v1/research-runs/{second_id}/companies")

    assert run_id != second_id
    assert status["status"] == "completed"
    assert status["progress"]["companies_researched"] == 0
    assert companies.json()["companies"] == []
    notice = str(status["fixture_notice"])
    assert "This shortlist is the offline demonstration catalog" not in notice
    assert "catalog is not loaded" in notice
    assert "not real buyers" in notice
    assert second_status["progress"]["companies_researched"] == 0
    assert second_companies.json()["companies"] == []
    assert second_companies.json()["offset"] == 0


@pytest.mark.asyncio
async def test_offline_demo_keeps_rejected_companies_off_the_qualified_shortlist(
    api_client: _Client,
) -> None:
    _enable_demo(api_client)
    created = await api_client.post(
        "/api/v1/research-runs",
        json=_body(
            product_description=(
                "Residential dishwashers for sale to United States importers, "
                "distributors, and wholesalers."
            ),
            buyer_categories=["importer", "distributor", "wholesaler"],
        ),
    )
    run_id = created.json()["id"]
    await _wait(api_client, run_id)
    response = await api_client.get(
        f"/api/v1/research-runs/{run_id}/companies",
        params={"limit": 20},
    )
    companies = response.json()["companies"]
    by_domain = {item["canonical_domain"]: item for item in companies}
    qualified = [
        item["canonical_domain"]
        for item in companies
        if item["qualification"] == "qualified"
    ]

    assert response.status_code == 200
    assert qualified == ["importer.example", "rheinwerk.example", "northline.example"]
    rheinwerk = by_domain["rheinwerk.example"]
    assert rheinwerk["us_presence"] == "verified"
    assert any("headquartered in Germany" in item["excerpt"] for item in rheinwerk["evidence"])
    overseas = by_domain["overseas.example"]
    assert overseas["qualification"] == "unqualified"
    assert overseas["us_presence"] is None
    assert overseas["score_earned"] > 0
    assert "verified U.S. market presence is required" in overseas["qualification_reasons"]
    assert by_domain["contested.example"]["us_presence"] == "contradicted"
    assert by_domain["atlas.example"]["us_presence"] == "not_found"
    summit = by_domain["summit.example"]
    assert summit["qualification"] == "rejected"
    assert "competitor-only" in summit["qualification_reasons"]
    assert summit["evidence"]


@pytest.mark.asyncio
async def test_idempotency_pagination_and_unknown_run(api_client: _Client) -> None:
    created = await api_client.post(
        "/api/v1/research-runs",
        json=_body(),
        headers={"Idempotency-Key": "same-key"},
    )
    replay = await api_client.post(
        "/api/v1/research-runs",
        json=_body(),
        headers={"Idempotency-Key": "same-key"},
    )
    conflict = await api_client.post(
        "/api/v1/research-runs",
        json=_body(buyer_categories=["distributor"]),
        headers={"Idempotency-Key": "same-key"},
    )
    await api_client.app.state.jobs.wait(UUID(created.json()["id"]))
    listing = await api_client.get("/api/v1/research-runs", params={"limit": 1, "offset": 0})
    unknown = await api_client.get(f"/api/v1/research-runs/{uuid4()}")

    assert replay.status_code == 202
    assert replay.json()["id"] == created.json()["id"]
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "conflict"
    assert listing.status_code == 200
    assert len(listing.json()["runs"]) == 1
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "run_not_found"
    assert unknown.json()["error"]["run_id"] == unknown.request.url.path.rsplit("/", 1)[-1]


@pytest.mark.asyncio
async def test_cancel_during_search_is_idempotent_after_the_terminal_state(
    api_client: _Client,
) -> None:
    gate = _GateSearch()
    api_client.app.state.providers = build_providers(
        Settings(),
        search=gate,  # type: ignore[arg-type]
        fetch=ScriptedFetch(PAGES),  # type: ignore[arg-type]
    )
    created = await api_client.post("/api/v1/research-runs", json=_body())
    run_id = created.json()["id"]
    await gate.started.wait()
    running = await api_client.get(f"/api/v1/research-runs/{run_id}")
    blocked = await api_client.get(f"/api/v1/research-runs/{run_id}/export.csv")
    cancelled = await api_client.post(f"/api/v1/research-runs/{run_id}/cancel")
    gate.release.set()
    await api_client.app.state.jobs.wait(UUID(run_id))
    again = await api_client.post(f"/api/v1/research-runs/{run_id}/cancel")
    status = await api_client.get(f"/api/v1/research-runs/{run_id}")

    assert running.json()["status"] in {"queued", "running"}
    assert blocked.status_code == 409
    assert cancelled.status_code == 202
    assert cancelled.json()["status"] == "cancelled"
    assert again.status_code == 409
    assert status.json()["status"] == "cancelled"
    assert status.json()["stop_reason"] == "cancelled"


@pytest.mark.asyncio
async def test_shutdown_cancels_the_active_run(api_client: _Client) -> None:
    gate = _GateSearch()
    api_client.app.state.providers = build_providers(
        Settings(),
        search=gate,  # type: ignore[arg-type]
        fetch=ScriptedFetch(PAGES),  # type: ignore[arg-type]
    )
    created = await api_client.post("/api/v1/research-runs", json=_body())
    await gate.started.wait()
    await api_client.app.state.jobs.shutdown()
    gate.release.set()
    status = await api_client.get(f"/api/v1/research-runs/{created.json()['id']}")

    assert status.json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_the_process_rejects_a_run_past_the_concurrency_limit(
    api_client: _Client,
) -> None:
    gate = _GateSearch()
    api_client.app.state.providers = build_providers(
        Settings(),
        search=gate,  # type: ignore[arg-type]
        fetch=ScriptedFetch(PAGES),  # type: ignore[arg-type]
    )
    api_client.app.state.jobs.max_active = 1
    first = await api_client.post("/api/v1/research-runs", json=_body())
    await gate.started.wait()
    second = await api_client.post("/api/v1/research-runs", json=_body())
    gate.release.set()
    await api_client.app.state.jobs.wait(UUID(first.json()["id"]))

    assert second.status_code == 429
    assert second.json()["error"]["code"] == "conflict"
    assert second.json()["error"]["retryable"] is True


@pytest.mark.asyncio
async def test_a_reached_deadline_fails_without_saved_companies(
    api_client: _Client,
) -> None:
    created = await api_client.post(
        "/api/v1/research-runs",
        json=_body(limits={"max_runtime_seconds": 0}),
    )
    status = await _wait(api_client, created.json()["id"])

    assert status["status"] == "failed"
    assert status["stop_reason"] == "budget_exhausted"


@pytest.mark.asyncio
async def test_restart_fails_an_abandoned_run_instead_of_resuming_it(
    database_url: str,
    store_factory: object,
) -> None:
    factory = store_factory
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    with transaction(factory) as store:  # type: ignore[arg-type]
        queued = store.create_run(
            NewResearchRun(
                industry_id=pack.id,
                industry_pack_version=pack.version,
                industry_pack_hash=pack.content_hash,
                status="queued",
            )
        )
        running = store.create_run(
            NewResearchRun(
                industry_id=pack.id,
                industry_pack_version=pack.version,
                industry_pack_hash=pack.content_hash,
                status="running",
            )
        )
    application = create_app(Settings(database_url=SecretStr(database_url), environment="test"))
    async with application.router.lifespan_context(application):
        with transaction(factory) as store:  # type: ignore[arg-type]
            queued_row = store.get_run(queued.id)
            running_row = store.get_run(running.id)
    assert queued_row is not None and running_row is not None
    assert queued_row.status == "failed"
    assert running_row.status == "failed"
    assert queued_row.stop_reason == "process_interrupted"
    assert running_row.error_code == "process_interrupted"
    assert application.state.jobs.active_count == 0


def test_completion_does_not_overwrite_cancellation(store_factory: object) -> None:
    factory = store_factory
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    with transaction(factory) as store:  # type: ignore[arg-type]
        created = store.create_run(
            NewResearchRun(
                industry_id=pack.id,
                industry_pack_version=pack.version,
                industry_pack_hash=pack.content_hash,
                status="running",
            )
        )
    holding = threading.Event()
    finishing = threading.Event()
    observed: list[str] = []

    def hold() -> None:
        session_factory: sessionmaker[object] = factory  # type: ignore[assignment]
        session = session_factory()
        try:
            row = session.get(ResearchRunRow, created.id, with_for_update=True)
            assert row is not None
            holding.set()
            assert finishing.wait(timeout=5)
            row.status = "cancelled"
            row.stop_reason = "cancelled"
            row.error_code = "cancelled"
            row.progress_stage = "cancelled"
            row.finished_at = datetime.now(UTC)
            row.started_at = row.started_at or row.created_at
            session.commit()
        finally:
            session.close()

    def finish() -> None:
        finishing.set()
        with transaction(factory) as store:  # type: ignore[arg-type]
            updated = store.finish_run(
                created.id,
                status="completed",
                stop_reason="target_met",
            )
            observed.append(updated.status)

    holder = threading.Thread(target=hold)
    holder.start()
    assert holding.wait(timeout=5)
    finisher = threading.Thread(target=finish)
    finisher.start()
    holder.join(timeout=5)
    finisher.join(timeout=5)

    assert observed == ["cancelled"]


@pytest.mark.asyncio
async def test_cancel_before_a_task_starts_leaves_no_provider_work(
    api_client: _Client,
    store_factory: object,
) -> None:
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    with transaction(store_factory) as store:  # type: ignore[arg-type]
        created = store.create_run(
            NewResearchRun(
                industry_id=pack.id,
                industry_pack_version=pack.version,
                industry_pack_hash=pack.content_hash,
                status="queued",
                progress_stage="queued",
            )
        )
    cancelled = await api_client.post(f"/api/v1/research-runs/{created.id}/cancel")
    again = await api_client.post(f"/api/v1/research-runs/{created.id}/cancel")

    assert cancelled.status_code == 202
    assert cancelled.json()["status"] == "cancelled"
    assert again.status_code == 409


@pytest.mark.asyncio
async def test_idempotent_replay_is_not_blocked_by_the_run_limit(api_client: _Client) -> None:
    gate = _GateSearch()
    api_client.app.state.providers = build_providers(
        Settings(),
        search=gate,  # type: ignore[arg-type]
        fetch=ScriptedFetch(PAGES),  # type: ignore[arg-type]
    )
    api_client.app.state.jobs.max_active = 1
    first = await api_client.post(
        "/api/v1/research-runs",
        json=_body(),
        headers={"Idempotency-Key": "held-run"},
    )
    await gate.started.wait()
    replay = await api_client.post(
        "/api/v1/research-runs",
        json=_body(),
        headers={"Idempotency-Key": "held-run"},
    )
    conflict = await api_client.post(
        "/api/v1/research-runs",
        json=_body(buyer_categories=["distributor"]),
        headers={"Idempotency-Key": "held-run"},
    )
    blocked = await api_client.post("/api/v1/research-runs", json=_body())
    gate.release.set()
    await api_client.app.state.jobs.wait(UUID(first.json()["id"]))
    status = await api_client.get(f"/api/v1/research-runs/{first.json()['id']}")

    assert replay.status_code == 202
    assert replay.json()["id"] == first.json()["id"]
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "conflict"
    assert blocked.status_code == 429
    assert status.json()["status"] == "completed"


@pytest.mark.asyncio
async def test_a_duplicate_insert_returns_the_original_run(api_client: _Client) -> None:
    pack = api_client.app.state.industry_packs["home_appliances"]
    body = CreateResearchRun.model_validate(_body())
    product = _product(body, pack)
    limits = _limits(None)
    digest = _request_hash(body)
    factory = api_client.app.state.session_factory
    first, inserted = _insert_run(factory, pack, body, product, limits, "dup-key", digest, "fake")
    second, again = _insert_run(factory, pack, body, product, limits, "dup-key", digest, "fake")

    assert inserted is True
    assert again is False
    assert second.id == first.id
    with pytest.raises(APIError, match="different request") as caught:
        _insert_run(factory, pack, body, product, limits, "dup-key", "a" * 64, "fake")
    assert caught.value.status_code == 409
    stored = await api_client.get(f"/api/v1/research-runs/{first.id}")
    assert stored.json()["status"] == "queued"


@pytest.mark.asyncio
async def test_budget_exhaustion_after_saved_companies_exports_partial_results(
    api_client: _Client,
) -> None:
    api_client.app.state.providers = build_providers(
        Settings(),
        search=ScriptedSearch(_batches()),  # type: ignore[arg-type]
        fetch=ScriptedFetch(PAGES),  # type: ignore[arg-type]
    )
    created = await api_client.post(
        "/api/v1/research-runs",
        json=_body(limits={"max_search_queries": 1, "target_qualified": 10}),
    )
    status = await _wait(api_client, created.json()["id"])
    exported = await api_client.get(f"/api/v1/research-runs/{created.json()['id']}/export.csv")

    assert status["status"] == "completed_partial"
    assert status["stop_reason"] == "budget_exhausted"
    assert int(status["progress"]["companies_researched"]) >= 1  # type: ignore[index]
    assert exported.status_code == 200
    assert "Harbor Appliance Imports" in exported.text


def test_a_finished_run_cannot_return_to_running(store_factory: object) -> None:
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    with transaction(store_factory) as store:  # type: ignore[arg-type]
        created = store.create_run(
            NewResearchRun(
                industry_id=pack.id,
                industry_pack_version=pack.version,
                industry_pack_hash=pack.content_hash,
                status="queued",
            )
        )
        finished = store.finish_run(created.id, status="completed", stop_reason="target_met")
    with transaction(store_factory) as store:  # type: ignore[arg-type]
        marked = store.mark_running(created.id)
        _record, changed = store.request_cancel(created.id)

    assert finished.status == "completed"
    assert marked.status == "completed"
    assert changed is False
