"""Write the machine-readable report and the Markdown summary from the same rows."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from app.evaluation.metrics import GoldView, MetricResult, PriceTable, RunView, evaluate
from app.evaluation.schema import DATASET_ID, EvaluationReport, MetricRow, UsageValue

_REPO_ROOT = Path(__file__).resolve().parents[3]
_REQUIRED = (
    "precision_at_5",
    "precision_at_10",
    "precision_available",
    "recall",
    "buyer_role_exact_set_accuracy",
    "per_role_precision_and_recall",
    "evidence_integrity",
    "claim_support",
    "duplicate_rate",
    "false_merge_count",
    "buying_signal_precision_by_directness",
    "per_run_latency_ms",
    "median_latency_ms",
    "provider_usage",
    "dollar_cost",
    "cost_per_qualified_buyer",
)


class ReportError(ValueError):
    """The report is incomplete or the fixture path was asked to claim a live run."""


def build_report(
    runs: list[RunView],
    gold: GoldView,
    *,
    dataset_id: str,
    dataset_version: int,
    industry_pack_id: str,
    pack_hash: str,
    pack_roles: list[str],
    command: str,
    live: bool,
    prices: PriceTable | None = None,
    timestamp: datetime | None = None,
    code_revision: str | None = None,
    code_revision_reason: str | None = None,
) -> EvaluationReport:
    """Calculate rows and attach dataset metadata. This does not call a provider."""
    if code_revision is None and code_revision_reason is None:
        code_revision, code_revision_reason = git_revision()
    rows = [
        _attach(result, dataset_id, pack_hash, live)
        for result in evaluate(
            runs,
            gold,
            pack_roles=pack_roles,
            live=live,
            prices=prices,
        )
    ]
    present = {row.metric for row in rows}
    missing = [name for name in _REQUIRED if name not in present]
    if missing:
        message = f"report is missing metrics: {', '.join(missing)}"
        raise ReportError(message)
    moment = timestamp or datetime.now(UTC)
    report = EvaluationReport(
        dataset_id=dataset_id,
        dataset_version=dataset_version,
        industry_pack_id=industry_pack_id,
        pack_hash=pack_hash,
        code_revision=code_revision,
        code_revision_reason=code_revision_reason,
        command=command,
        timestamp=moment.isoformat(),
        live=live,
        benchmark_kind="live_research" if live else "offline_fixture",
        business_effectiveness="unmeasured",
        rows=rows,
    )
    if not live:
        require_fixture(report)
    return report


def require_fixture(report: EvaluationReport) -> None:
    """Reject a fixture report that claims a live run."""
    if report.live or report.benchmark_kind != "offline_fixture":
        message = "fixture evaluation cannot write live=true"
        raise ReportError(message)
    if report.dataset_id != DATASET_ID and report.dataset_id == "":
        message = "fixture report is missing a dataset id"
        raise ReportError(message)


def write_report(report: EvaluationReport, output_dir: Path) -> tuple[Path, Path]:
    """Write report.json and report.md. The Markdown is rendered from the rows."""
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "report.json"
    markdown_path = output_dir / "report.md"
    payload = report.model_dump(mode="json")
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, markdown_path


def render_markdown(report: EvaluationReport) -> str:
    """Summarize the calculated rows. No score in this text is typed by hand."""
    if report.live:
        kind = (
            "This is a live research observation. Recall is open-world. "
            "It is not an offline fixture benchmark."
        )
    else:
        kind = (
            "This is an offline fixture benchmark. `live` is false. "
            "It is not a live research observation."
        )
    lines = [
        "# BuyerScout evaluation report",
        "",
        kind,
        "Real-world buyer-discovery effectiveness is unmeasured.",
        "",
        f"- Dataset: `{report.dataset_id}` version {report.dataset_version}",
        f"- Industry pack: `{report.industry_pack_id}` `{report.pack_hash}`",
        f"- Command: `{report.command}`",
        f"- Code revision: `{report.code_revision or report.code_revision_reason}`",
        f"- Generated at: `{report.timestamp}`",
        f"- Live: `{str(report.live).lower()}`",
        "",
        "| Metric | Slice | Value | Unit | Reason |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in report.rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    row.metric,
                    _slice(row),
                    _value(row),
                    row.unit,
                    row.reason or "",
                )
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "Fixture precision is not production precision.",
            (
                "Dollar cost is null unless a checked-in price table "
                "with an effective date is present."
            ),
            "",
        ]
    )
    return "\n".join(lines)


def git_revision(root: Path | None = None) -> tuple[str | None, str | None]:
    """Return the current git revision, or null with a reason when git cannot."""
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root or _REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None, "revision_unavailable"
    revision = completed.stdout.strip()
    if len(revision) != 40:
        return None, "revision_unavailable"
    return revision, None


def _attach(result: MetricResult, dataset_id: str, pack_hash: str, live: bool) -> MetricRow:
    return MetricRow(
        metric=result.metric,
        value=result.value,
        unit=result.unit,
        dataset_id=dataset_id,
        pack_hash=pack_hash,
        live=live,
        reason=result.reason,
        available_count=result.available_count,
        case_id=result.case_id,
        role=result.role,
        directness=result.directness,
        measure=result.measure,
        numerator=result.numerator,
        denominator=result.denominator,
    )


def _slice(row: MetricRow) -> str:
    parts = [part for part in (row.case_id, row.role, row.directness, row.measure) if part]
    if row.available_count is not None:
        parts.append(f"available={row.available_count}")
    return ", ".join(parts)


def _value(row: MetricRow) -> str:
    if isinstance(row.value, UsageValue):
        dumped = row.value.model_dump(mode="json")
        return json.dumps(dumped, sort_keys=True)
    if isinstance(row.value, float):
        return f"{row.value:.6f}"
    if row.value is None:
        return "null"
    return str(row.value)
