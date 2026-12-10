"""Schema for a versioned evaluation dataset.

Gold labels live beside the provider responses. Loading this schema does not
run research and does not pass the buyer list to discovery.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MARKER = "GOLD_LABEL_NOT_FOR_DISCOVERY"
DATASET_ID = "home_appliances_v1"
_BUDGET_FIELDS = frozenset(
    {
        "max_iterations",
        "target_qualified",
        "max_discovered_companies",
        "max_search_queries",
        "max_results_per_query",
        "max_pages_per_company",
        "max_page_bytes",
        "max_llm_calls",
        "max_runtime_seconds",
        "fetch_concurrency",
        "llm_concurrency",
        "http_connect_timeout_seconds",
        "http_read_timeout_seconds",
        "max_redirects",
        "max_attempts",
        "llm_timeout_seconds",
    }
)


class SearchHit(BaseModel):
    """One offline search result. This is provider output, not a gold label."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)
    title: str = Field(min_length=1, max_length=300)
    snippet: str = Field(min_length=1, max_length=1000)
    rank: int = Field(ge=1, le=5)


class ProviderResponses(BaseModel):
    """Scripted search batches and page bodies for one case."""

    model_config = ConfigDict(extra="forbid")

    search_batches: list[list[SearchHit]] = Field(min_length=1)
    pages: dict[str, str]


class ResearchInput(BaseModel):
    """The operator request. It does not contain the gold buyer list."""

    model_config = ConfigDict(extra="forbid")

    product_description: str = Field(min_length=20, max_length=5000)
    regions: list[str] = Field(default_factory=list)
    buyer_categories: list[str] = Field(default_factory=list)
    budget: dict[str, int] = Field(default_factory=dict)
    expire_after_fetches: int | None = Field(default=None, ge=1, le=20)

    @field_validator("budget")
    @classmethod
    def budget_fields_are_known(cls, value: dict[str, int]) -> dict[str, int]:
        unknown = sorted(set(value) - _BUDGET_FIELDS)
        if unknown:
            message = f"unknown budget field: {', '.join(unknown)}"
            raise ValueError(message)
        return value


class BuyerLabel(BaseModel):
    """Human judgment that a registrable domain is or is not a relevant buyer."""

    model_config = ConfigDict(extra="forbid")

    domain: str = Field(min_length=1, max_length=253)
    relevant_buyer: bool
    headquarters_country: str | None = Field(default=None, min_length=2, max_length=80)
    note: str = ""


class RoleLabel(BaseModel):
    """Gold commercial-role set for one registrable domain."""

    model_config = ConfigDict(extra="forbid")

    domain: str = Field(min_length=1, max_length=253)
    roles: list[str] = Field(default_factory=list)


class DuplicateCluster(BaseModel):
    """Domains a human considers one organization."""

    model_config = ConfigDict(extra="forbid")

    cluster_id: str = Field(min_length=1, max_length=80)
    domains: list[str] = Field(min_length=2)

    @field_validator("domains")
    @classmethod
    def domains_are_unique(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            message = "duplicate cluster domains must be unique"
            raise ValueError(message)
        return value


class ClaimJudgment(BaseModel):
    """Whether a human says the cited claim is supported by its excerpt."""

    model_config = ConfigDict(extra="forbid")

    domain: str
    claim_type: str
    value: str
    supported: bool


class SignalLabel(BaseModel):
    """A gold buying signal identified by type and evidence URL."""

    model_config = ConfigDict(extra="forbid")

    domain: str
    signal_type: str
    directness: Literal["direct", "indirect", "inferred"]
    evidence_url: str


class GoldLabels(BaseModel):
    """Labels authored for the case. None means that label family is absent."""

    model_config = ConfigDict(extra="forbid")

    buyers: list[BuyerLabel] | None
    roles: list[RoleLabel] | None
    duplicate_clusters: list[DuplicateCluster] | None
    claim_judgments: list[ClaimJudgment] | None
    buying_signals: list[SignalLabel] | None
    provenance_note: str = Field(min_length=1)

    @model_validator(mode="after")
    def note_marks_human_labels(self) -> GoldLabels:
        if MARKER not in self.provenance_note:
            message = "gold provenance note must carry the human-label marker"
            raise ValueError(message)
        return self


class EvaluationCase(BaseModel):
    """One research input, its offline provider responses, and independent labels."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    dataset_id: str
    version: int = Field(ge=1)
    industry_pack_id: str
    industry_pack_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    coverage: list[str] = Field(min_length=1)
    research_input: ResearchInput
    provider_responses: ProviderResponses
    gold: GoldLabels


class EvaluationDataset(BaseModel):
    """A versioned fixture dataset."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    version: int = Field(ge=1)
    industry_pack_id: str
    industry_pack_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    label_provenance: str = Field(min_length=1)
    held_out_domains: list[str] = Field(min_length=1)
    cases: list[EvaluationCase] = Field(min_length=1)

    @model_validator(mode="after")
    def cases_match_the_dataset_and_hide_gold(self) -> EvaluationDataset:
        if MARKER not in self.label_provenance:
            message = "dataset provenance must carry the human-label marker"
            raise ValueError(message)
        identifiers = [case.case_id for case in self.cases]
        if len(identifiers) != len(set(identifiers)):
            message = "case ids must be unique"
            raise ValueError(message)
        for case in self.cases:
            if case.dataset_id != self.dataset_id or case.version != self.version:
                message = f"{case.case_id} does not match the dataset id and version"
                raise ValueError(message)
            if (
                case.industry_pack_id != self.industry_pack_id
                or case.industry_pack_hash != self.industry_pack_hash
            ):
                message = f"{case.case_id} does not match the expected industry pack"
                raise ValueError(message)
        discovery = {
            "cases": [
                {
                    "research_input": case.research_input.model_dump(mode="json"),
                    "provider_responses": case.provider_responses.model_dump(mode="json"),
                }
                for case in self.cases
            ]
        }
        blob = json.dumps(discovery)
        if MARKER in blob:
            message = "gold marker leaked into research input or provider responses"
            raise ValueError(message)
        labeled = {
            buyer.domain
            for case in self.cases
            if case.gold.buyers is not None
            for buyer in case.gold.buyers
        }
        for domain in self.held_out_domains:
            if domain not in labeled:
                message = f"held-out domain {domain} has no gold buyer label"
                raise ValueError(message)
            if domain in blob:
                message = f"held-out domain {domain} leaked into discovery input"
                raise ValueError(message)
        return self


class UsageValue(BaseModel):
    """Measured provider usage. Token counts stay null when the provider omits them."""

    model_config = ConfigDict(extra="forbid")

    search_calls: int = Field(ge=0)
    page_fetches: int = Field(ge=0)
    llm_calls: int = Field(ge=0)
    procurement_calls: int = Field(ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    token_reason: str | None = None


class MetricRow(BaseModel):
    """One calculated metric. A reason means the value is null."""

    model_config = ConfigDict(extra="forbid")

    metric: str
    value: float | int | UsageValue | None
    unit: str
    dataset_id: str
    pack_hash: str
    live: bool
    reason: str | None = None
    available_count: int | None = None
    case_id: str | None = None
    role: str | None = None
    directness: str | None = None
    measure: Literal["precision", "recall"] | None = None
    numerator: int | None = None
    denominator: int | None = None
    aggregation: Literal["pooled", "per_case", "macro", "diagnostic"] = "pooled"

    @model_validator(mode="after")
    def reason_and_value_are_exclusive(self) -> MetricRow:
        if self.reason is not None and self.value is not None:
            message = "a metric with a reason must have a null value"
            raise ValueError(message)
        if self.reason is None and self.value is None:
            message = "a metric needs a value or a reason"
            raise ValueError(message)
        return self


class EvaluationReport(BaseModel):
    """Machine-readable benchmark report. Scores come from the harness."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    dataset_version: int
    industry_pack_id: str
    pack_hash: str
    code_revision: str | None
    code_revision_reason: str | None = None
    command: str
    timestamp: str
    live: bool
    provider_mode: Literal["fake", "live"]
    benchmark_kind: Literal["offline_fixture", "live_research"]
    business_effectiveness: Literal["unmeasured"]
    rows: list[MetricRow]

    @model_validator(mode="after")
    def kind_matches_the_live_flag(self) -> EvaluationReport:
        if self.live and self.benchmark_kind != "live_research":
            message = "a live report must use the live research kind"
            raise ValueError(message)
        if not self.live and self.benchmark_kind != "offline_fixture":
            message = "a fixture report must use the offline fixture kind"
            raise ValueError(message)
        if self.live and self.provider_mode != "live":
            message = "a live report must record live provider mode"
            raise ValueError(message)
        if not self.live and self.provider_mode != "fake":
            message = "a fixture report must record fake provider mode"
            raise ValueError(message)
        if any(row.live != self.live for row in self.rows):
            message = "every row must repeat the report live flag"
            raise ValueError(message)
        if self.code_revision is None and self.code_revision_reason is None:
            message = "a missing code revision needs a reason"
            raise ValueError(message)
        return self
