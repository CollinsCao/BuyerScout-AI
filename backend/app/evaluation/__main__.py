"""Offline fixture evaluation.

From `backend/`:

    uv run python -m app.evaluation --dataset home_appliances_v1
    --output ../docs/evaluation/home_appliances_v1

The command does not call Tavily, Firecrawl, SAM.gov, Anthropic, or an external
website. It refuses to write live=true. The live command is `python -m app.evaluation.live`.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from app.evaluation.load import DatasetError, dataset_path, load_dataset
from app.evaluation.report import build_report, write_report
from app.evaluation.runner import OfflineModeError, PackHashError, run_dataset
from app.evaluation.schema import DATASET_ID


def main(argv: list[str] | None = None) -> int:
    """Load the dataset, run it offline, and write the report."""
    parser = argparse.ArgumentParser(description="Run the offline BuyerScout evaluation.")
    parser.add_argument("--dataset", default=DATASET_ID)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    source = dataset_path(args.dataset).resolve()
    if output == source.parent or source.parent in output.parents:
        print("evaluation output must be a separate directory", file=sys.stderr)
        return 2
    try:
        dataset = load_dataset(args.dataset)
        observations, gold, pack = asyncio.run(run_dataset(dataset))
    except (DatasetError, PackHashError, OfflineModeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    command = "uv run python -m app.evaluation " + " ".join(
        argv if argv is not None else sys.argv[1:]
    )
    report = build_report(
        observations,
        gold,
        dataset_id=dataset.dataset_id,
        dataset_version=dataset.version,
        industry_pack_id=pack.id,
        pack_hash=pack.content_hash,
        pack_roles=[role.id for role in pack.roles],
        command=command,
        live=False,
    )
    json_path, markdown_path = write_report(report, output)
    print(f"dataset_id: {report.dataset_id}")
    print(f"pack_hash: {report.pack_hash}")
    print("live: false")
    print(f"report_json: {json_path}")
    print(f"report_markdown: {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
