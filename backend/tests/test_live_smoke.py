"""The live smoke command reports pending work and does not call providers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

import pytest
from pydantic import SecretStr
from tests.network_guard import block_network

from app.core.config import Settings
from app.live_smoke import (
    build_report,
    check_provider,
    connectivity_limits,
    execute_research_smoke,
    main,
    smoke_limits,
)
from app.persistence.records import ResearchRunRecord
from app.providers.budget import BudgetLimits
from app.providers.fakes import FakePageFetchProvider, FakeSearchProvider
from app.providers.llm import FakeLlmProvider, LlmUsage
from app.providers.registry import ProviderRun, build_providers
from app.providers.url_policy import ExampleDnsResolver, UrlPolicy
from app.workflow.research import ResearchOutcome


class _Sessions:
    """In-memory run insert. This does not open PostgreSQL."""

    def __init__(self) -> None:
        self.record: ResearchRunRecord | None = None

    def transaction(self) -> _Sessions:
        return self

    def __enter__(self) -> _Sessions:
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def create_run(self, draft: object) -> ResearchRunRecord:
        from app.persistence.records import NewResearchRun

        if not isinstance(draft, NewResearchRun):
            message = "expected a research run draft"
            raise TypeError(message)
        self.record = ResearchRunRecord(
            id=uuid4(),
            created_at=datetime(2026, 12, 8, tzinfo=UTC),
            **draft.model_dump(),
        )
        return self.record


def _live_settings() -> Settings:
    return Settings(
        live_mode=True,
        tavily_api_key=SecretStr("tvly-secret-value"),
        anthropic_api_key=SecretStr("sk-secret-value"),
        anthropic_model="claude-haiku-5-5",
    )


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    block_network(monkeypatch, "live smoke test opened a network socket")


def test_live_smoke_stays_pending_without_approval_or_credentials(monkeypatch) -> None:
    monkeypatch.delenv("BUYERSCOUT_LIVE_SMOKE_APPROVED", raising=False)
    report = build_report(Settings())
    text = "\n".join(report.lines)

    assert report.pending is True
    assert "residential dishwashers" in text
    assert "tavily_key_present: False" in text
    assert "anthropic_model: unset" in text
    assert "enabled_providers: tavily, direct_fetch, anthropic" in text
    assert "smoke_max_search_queries: 2" in text
    assert "ordinary_max_search_queries: 12" in text
    assert "tavily_published_payg_usd_per_credit: 0.008" in text
    assert "tavily_account_cost_usd: unknown" in text
    assert "estimated_max_cost_usd: unknown" in text
    assert smoke_limits().max_llm_calls < BudgetLimits().max_llm_calls
    assert connectivity_limits().max_search_queries == 1
    assert "tvly-" not in text
    assert "sk-" not in text


def test_live_smoke_stays_pending_when_credentials_exist_without_approval(monkeypatch) -> None:
    monkeypatch.delenv("BUYERSCOUT_LIVE_SMOKE_APPROVED", raising=False)
    report = build_report(_live_settings())

    assert report.pending is True
    assert "tvly-secret-value" not in "\n".join(report.lines)
    assert "tavily_key_present: True" in report.lines
    assert "anthropic_model: claude-haiku-5-5" in report.lines


def test_default_command_does_not_call_a_provider_after_approval(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("BUYERSCOUT_LIVE_SMOKE_APPROVED", "yes")
    monkeypatch.setenv("BUYERSCOUT_LIVE_MODE", "true")
    monkeypatch.setenv("BUYERSCOUT_TAVILY_API_KEY", "tvly-secret-value")
    monkeypatch.setenv("BUYERSCOUT_ANTHROPIC_API_KEY", "sk-secret-value")
    monkeypatch.setenv("BUYERSCOUT_ANTHROPIC_MODEL", "claude-haiku-5-5")
    monkeypatch.delenv("BUYERSCOUT_DATABASE_URL", raising=False)

    assert main([]) == 0
    text = capsys.readouterr().out
    assert "LIVE_SMOKE_AUTHORIZED" in text
    assert "LIVE_SMOKE_PENDING" not in text
    assert "check tavily" in text
    assert "tvly-secret-value" not in text


def test_named_commands_fail_closed_without_approval_or_a_database(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("BUYERSCOUT_LIVE_SMOKE_APPROVED", raising=False)
    assert main(["check", "tavily"]) == 2
    assert "LIVE_SMOKE_PENDING" in capsys.readouterr().out

    monkeypatch.setenv("BUYERSCOUT_LIVE_SMOKE_APPROVED", "yes")
    monkeypatch.setenv("BUYERSCOUT_LIVE_MODE", "true")
    monkeypatch.setenv("BUYERSCOUT_TAVILY_API_KEY", "tvly-secret-value")
    monkeypatch.setenv("BUYERSCOUT_ANTHROPIC_API_KEY", "sk-secret-value")
    monkeypatch.setenv("BUYERSCOUT_ANTHROPIC_MODEL", "claude-haiku-5-5")
    monkeypatch.delenv("BUYERSCOUT_DATABASE_URL", raising=False)
    assert main(["research"]) == 2
    assert "database_url_present: False" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_connectivity_and_research_use_injected_providers(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("BUYERSCOUT_LIVE_SMOKE_APPROVED", "yes")
    settings = _live_settings()
    registry = build_providers(
        settings,
        search=FakeSearchProvider(scenario="success"),
        fetch=FakePageFetchProvider(),
        llm=FakeLlmProvider(
            payloads={"smoke_ping": {"ok": True}},
            usage=LlmUsage(input_tokens=4, output_tokens=1),
        ),
        url_policy=UrlPolicy(ExampleDnsResolver()),
        limits=BudgetLimits(),
        request_policy=None,
    )
    code = await check_provider(settings, "tavily", registry=registry)
    anthropic = await check_provider(settings, "anthropic", registry=registry)
    text = capsys.readouterr().out
    sessions = _Sessions()
    seen: dict[str, object] = {}

    async def runner(**kwargs: object) -> ResearchOutcome:
        seen["existing"] = kwargs["existing_run_id"]
        run = cast(ProviderRun, kwargs["run"])
        assert run.budget.limits.max_search_queries == 2
        return ResearchOutcome(
            run_id=kwargs["existing_run_id"],  # type: ignore[arg-type]
            status="completed",
            stop_reason="iterations_exhausted",
            iteration=1,
            companies=[],
            qualified=[],
            errors=["provider_timeout: https://importer.example/catalog"],
            discarded=[],
            executed_queries=["residential dishwashers"],
        )

    research = await execute_research_smoke(
        settings,
        registry=registry,
        sessions=sessions,  # type: ignore[arg-type]
        runner=runner,
    )
    research_text = capsys.readouterr().out

    assert code == 0
    assert anthropic == 0
    assert "LIVE_SMOKE_CONNECTIVITY_OK" in text
    assert "input_tokens: 4" in text
    assert "tvly-secret-value" not in text
    assert "https://" not in text
    assert research == 0
    assert sessions.record is not None
    assert sessions.record.provider_mode == "live"
    assert seen["existing"] == sessions.record.id
    assert "qualified_count: 0" in research_text
    assert "LIVE_SMOKE_RESEARCH_OK" in research_text
    assert "provider_timeout: https://importer.example/catalog" in research_text
