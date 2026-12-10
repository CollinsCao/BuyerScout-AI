"""The live evaluation command stays closed unless the operator approves it."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from app.evaluation.live import (
    assert_product_has_no_gold,
    main,
    operator_product,
    refusal_reason,
)
from app.evaluation.metrics import GoldView, RunView, evaluate
from app.evaluation.schema import UsageValue


def test_live_command_refuses_when_live_mode_is_off(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("BUYERSCOUT_LIVE_MODE", raising=False)
    monkeypatch.delenv("BUYERSCOUT_EVALUATION_LIVE_APPROVED", raising=False)

    assert refusal_reason(False, "") == "live evaluation refused because live mode is off"
    assert refusal_reason(True, "") == (
        "live evaluation refused without BUYERSCOUT_EVALUATION_LIVE_APPROVED=yes"
    )
    assert refusal_reason(True, "yes") is None
    assert main([]) == 2


def test_operator_product_does_not_include_gold_domains() -> None:
    product = operator_product("Residential dishwashers for export to the United States.")
    assert_product_has_no_gold(product, ("unretrieved-buyer.example", "cedar-imports.example"))


def test_ci_workflow_does_not_call_live_evaluation() -> None:
    workflow = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
    text = workflow.read_text(encoding="utf-8")
    assert "app.evaluation.live" not in text
    assert "python -m app.evaluation " in text


def test_live_metric_report_keeps_recall_open_world() -> None:
    now = datetime(2026, 6, 1, tzinfo=UTC)
    rows = evaluate(
        [
            RunView(
                case_id="live",
                started_at=now,
                finished_at=now,
                companies=(),
                claims=(),
                citations=(),
                documents={},
                document_domains={},
                signals=(),
                usage=UsageValue(
                    search_calls=1,
                    page_fetches=0,
                    llm_calls=1,
                    procurement_calls=0,
                    token_reason="tokens_not_returned",
                ),
            )
        ],
        GoldView(
            buyers={"cedar-imports.example": True},
            roles=None,
            clusters=None,
            claims=None,
            signals=None,
        ),
        pack_roles=("importer",),
        live=True,
        prices=None,
    )
    recall = next(row for row in rows if row.metric == "recall")
    qualified_recall = next(row for row in rows if row.metric == "qualified_buyer_recall")
    assert recall.value is None
    assert recall.reason == "open_world"
    assert qualified_recall.value is None
    assert qualified_recall.reason == "open_world"
