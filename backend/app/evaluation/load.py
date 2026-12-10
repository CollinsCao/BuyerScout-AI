"""Load and validate a checked-in evaluation dataset."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from app.evaluation.metrics import GoldView
from app.evaluation.schema import DATASET_ID, EvaluationDataset

_DATASETS = Path(__file__).resolve().parents[2] / "evaluation" / "datasets"


class DatasetError(ValueError):
    """The requested dataset is missing or does not match its schema."""


def dataset_path(dataset_id: str) -> Path:
    """Return the checked-in module for one dataset id."""
    return _DATASETS / f"{dataset_id}.py"


def load_dataset(dataset_id: str = DATASET_ID) -> EvaluationDataset:
    """Load one dataset and validate it. This does not run research."""
    path = dataset_path(dataset_id)
    if not path.is_file():
        message = f"evaluation dataset {dataset_id} is not checked in"
        raise DatasetError(message)
    spec = importlib.util.spec_from_file_location(f"buyerscout_dataset_{dataset_id}", path)
    if spec is None or spec.loader is None:
        message = f"evaluation dataset {dataset_id} could not be loaded"
        raise DatasetError(message)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    raw = getattr(module, "DATASET", None)
    if not isinstance(raw, dict):
        message = f"evaluation dataset {dataset_id} has no DATASET mapping"
        raise DatasetError(message)
    try:
        dataset = EvaluationDataset.model_validate(raw)
    except ValueError as exc:
        message = f"evaluation dataset {dataset_id} failed schema validation"
        raise DatasetError(message) from exc
    if dataset.dataset_id != dataset_id:
        message = "loaded dataset id does not match the requested id"
        raise DatasetError(message)
    return dataset


def gold_view(dataset: EvaluationDataset) -> GoldView:
    """Pool human labels. A family that no case supplies stays absent."""
    return GoldView(
        buyers=_buyers(dataset),
        roles=_roles(dataset),
        clusters=_clusters(dataset),
        claims=_claims(dataset),
        signals=_signals(dataset),
    )


def _buyers(dataset: EvaluationDataset) -> dict[str, bool] | None:
    if all(case.gold.buyers is None for case in dataset.cases):
        return None
    pooled: dict[str, bool] = {}
    for case in dataset.cases:
        if case.gold.buyers is None:
            continue
        for buyer in case.gold.buyers:
            pooled[buyer.domain] = buyer.relevant_buyer
    return pooled


def _roles(dataset: EvaluationDataset) -> dict[str, frozenset[str]] | None:
    if all(case.gold.roles is None for case in dataset.cases):
        return None
    pooled: dict[str, frozenset[str]] = {}
    for case in dataset.cases:
        if case.gold.roles is None:
            continue
        for label in case.gold.roles:
            pooled[label.domain] = frozenset(label.roles)
    return pooled


def _clusters(dataset: EvaluationDataset) -> tuple[frozenset[str], ...] | None:
    if all(case.gold.duplicate_clusters is None for case in dataset.cases):
        return None
    pooled: list[frozenset[str]] = []
    for case in dataset.cases:
        if case.gold.duplicate_clusters is None:
            continue
        pooled.extend(frozenset(cluster.domains) for cluster in case.gold.duplicate_clusters)
    return tuple(pooled)


def _claims(dataset: EvaluationDataset) -> dict[tuple[str, str, str], bool] | None:
    if all(case.gold.claim_judgments is None for case in dataset.cases):
        return None
    pooled: dict[tuple[str, str, str], bool] = {}
    for case in dataset.cases:
        if case.gold.claim_judgments is None:
            continue
        for judgment in case.gold.claim_judgments:
            pooled[(judgment.domain, judgment.claim_type, judgment.value)] = judgment.supported
    return pooled


def _signals(dataset: EvaluationDataset) -> frozenset[tuple[str, str]] | None:
    if all(case.gold.buying_signals is None for case in dataset.cases):
        return None
    pooled: set[tuple[str, str]] = set()
    for case in dataset.cases:
        if case.gold.buying_signals is None:
            continue
        for signal in case.gold.buying_signals:
            pooled.add((signal.signal_type, signal.evidence_url))
    return frozenset(pooled)
