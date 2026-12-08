"""The live smoke command reports pending work and does not call providers."""

from __future__ import annotations

from pydantic import SecretStr

from app.core.config import Settings
from app.live_smoke import build_report


def test_live_smoke_stays_pending_without_approval_or_credentials(monkeypatch) -> None:
    monkeypatch.delenv("BUYERSCOUT_LIVE_SMOKE_APPROVED", raising=False)
    report = build_report(Settings())
    text = "\n".join(report.lines)

    assert report.pending is True
    assert "residential dishwashers" in text
    assert "tavily_key_present: False" in text
    assert "estimated_max_cost_usd: unknown" in text
    assert "tvly-" not in text
    assert "sk-" not in text


def test_live_smoke_stays_pending_when_credentials_exist_without_approval(monkeypatch) -> None:
    monkeypatch.delenv("BUYERSCOUT_LIVE_SMOKE_APPROVED", raising=False)
    report = build_report(
        Settings(
            live_mode=True,
            tavily_api_key=SecretStr("tvly-secret-value"),
            anthropic_api_key=SecretStr("sk-secret-value"),
            anthropic_model="claude-haiku-5-5",
        )
    )

    assert report.pending is True
    assert "tvly-secret-value" not in "\n".join(report.lines)
    assert "tavily_key_present: True" in report.lines
