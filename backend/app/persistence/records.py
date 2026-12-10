"""Typed records for the architecture data model.

These objects are industry-agnostic. Role ids are strings supplied by the
caller. Score components are integers. The normalized score is the integer
ratio `score_earned / score_applicable`, not a binary float.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.persistence.errors import PersistenceError

RunStatus = Literal[
    "queued",
    "running",
    "completed",
    "completed_partial",
    "failed",
    "cancelled",
]
UsPresence = Literal["verified", "not_found", "contradicted"]
EvidenceSource = Literal["search_snippet", "page_extract", "procurement_notice"]
ClaimType = Literal[
    "legal_name",
    "website",
    "us_presence",
    "business_description",
    "geographic_coverage",
    "product_or_service",
    "public_contact",
    "product_relevance",
]
ClaimStatus = Literal["verified", "inferred", "unverified", "contradicted"]
RoleStatus = Literal["verified", "inferred"]
Qualification = Literal["qualified", "unqualified", "rejected", "unprocessed"]
SignalType = Literal[
    "procurement_opportunity",
    "request_for_proposal",
    "new_facility",
    "infrastructure_expansion",
    "product_portfolio_expansion",
    "technology_upgrade",
]
Directness = Literal["direct", "indirect", "inferred"]
Strength = Literal["low", "medium", "high"]
_IDENTIFIER = r"^[a-z][a-z0-9_]{0,63}$"


class ProvenanceRecord(BaseModel):
    """Who produced a stored structure."""

    model_config = ConfigDict(extra="forbid")

    extractor_kind: Literal["rule", "llm"]
    name: str = Field(min_length=1, max_length=80)
    version: str = Field(min_length=1, max_length=40)
    model: str | None = Field(default=None, max_length=80)
    prompt_version: str | None = Field(default=None, max_length=40)
    schema_version: str = Field(min_length=1, max_length=40)


class NewResearchRun(BaseModel):
    """Fields required to insert one research run."""

    model_config = ConfigDict(extra="forbid")

    industry_id: str = Field(pattern=_IDENTIFIER)
    industry_pack_version: int = Field(ge=1)
    industry_pack_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: RunStatus = "queued"
    input_payload: dict[str, str] = Field(default_factory=dict)
    stop_reason: str | None = Field(default=None, max_length=80)
    error_code: str | None = Field(default=None, max_length=80)
    budgets: dict[str, int] = Field(default_factory=dict)
    usage: dict[str, int] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=200)
    request_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    progress_stage: str | None = Field(default=None, max_length=40)
    provider_mode: Literal["fake", "demo", "live"] = "fake"

    @field_validator("budgets", "usage")
    @classmethod
    def values_are_exact_integers(cls, value: dict[str, int]) -> dict[str, int]:
        _reject_non_integers(value)
        return value


class ResearchRunRecord(NewResearchRun):
    """A research run read back from the database."""

    id: UUID
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class NewCompany(BaseModel):
    """A company identified by an internal id, never by its domain."""

    model_config = ConfigDict(extra="forbid")

    canonical_name: str = Field(min_length=1, max_length=300)
    canonical_domain: str | None = Field(default=None, max_length=253)
    alternative_names: list[str] = Field(default_factory=list)
    alternative_domains: list[str] = Field(default_factory=list)
    parent_company_id: UUID | None = None
    website_url: str | None = Field(default=None, max_length=2048)
    us_presence: UsPresence | None = None
    description: str | None = Field(default=None, max_length=4000)
    geographies: list[str] = Field(default_factory=list)
    products_and_services: list[str] = Field(default_factory=list)

    @field_validator("canonical_domain", "website_url", mode="before")
    @classmethod
    def blank_is_missing(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("canonical_domain")
    @classmethod
    def domain_is_normalized(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_domain(value)

    @field_validator("alternative_domains")
    @classmethod
    def alternative_domains_are_normalized(cls, value: list[str]) -> list[str]:
        return [normalize_domain(item) for item in value]

    @field_validator("website_url")
    @classmethod
    def website_is_http(cls, value: str | None) -> str | None:
        if value is not None:
            require_http_url(value)
        return value


class CompanyRecord(NewCompany):
    """A stored company."""

    id: UUID
    created_at: datetime
    updated_at: datetime


class NewEvidence(BaseModel):
    """One source attached to a company inside one run."""

    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    run_id: UUID
    url: str = Field(min_length=1, max_length=2048)
    registrable_domain: str = Field(min_length=1, max_length=253)
    source_type: EvidenceSource
    published_at: date | None = None
    retrieved_at: datetime
    last_verified_at: datetime | None = None
    expires_at: datetime | None = None
    freshness_policy: str = Field(min_length=1, max_length=80)
    content_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    excerpt: str = Field(min_length=1, max_length=4000)
    http_status: int | None = Field(default=None, ge=100, le=599)
    provider: str = Field(min_length=1, max_length=80)
    byte_length: int | None = Field(default=None, ge=0)
    content_quality: Literal["substantive", "boilerplate", "insufficient", "unassessed"] = (
        "unassessed"
    )

    @field_validator("url")
    @classmethod
    def url_is_http(cls, value: str) -> str:
        require_http_url(value)
        return value

    @field_validator("registrable_domain")
    @classmethod
    def domain_is_normalized(cls, value: str) -> str:
        return normalize_domain(value)


class EvidenceRecord(NewEvidence):
    """Stored evidence."""

    id: UUID


class NewClaim(BaseModel):
    """A claim that cites the evidence rows supporting it."""

    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    run_id: UUID
    claim_type: ClaimType
    value: str = Field(min_length=1, max_length=2000)
    status: ClaimStatus
    evidence_ids: list[UUID] = Field(default_factory=list)
    provenance: ProvenanceRecord


class ClaimRecord(NewClaim):
    """A stored claim."""

    id: UUID


class NewCompanyRole(BaseModel):
    """One commercial role for a company in one run."""

    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    run_id: UUID
    role: str = Field(pattern=_IDENTIFIER)
    status: RoleStatus
    evidence_ids: list[UUID] = Field(default_factory=list)
    provenance: ProvenanceRecord


class CompanyRoleRecord(NewCompanyRole):
    """A stored role assignment."""

    id: UUID


class NewBuyingSignal(BaseModel):
    """One purchasing signal. Direct signals require a source date."""

    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    run_id: UUID
    signal_type: SignalType
    directness: Directness
    strength: Strength
    source_date: date | None = None
    evidence_id: UUID
    summary: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def direct_signal_has_a_date(self) -> NewBuyingSignal:
        if self.directness == "direct" and self.source_date is None:
            message = "direct signal requires a source date"
            raise ValueError(message)
        return self


class BuyingSignalRecord(NewBuyingSignal):
    """A stored buying signal."""

    id: UUID


class NewRunCompany(BaseModel):
    """The per-run qualification view. Points stay integers."""

    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    company_id: UUID
    qualification: Qualification
    score_earned: int | None = None
    score_applicable: int | None = None
    component_scores: dict[str, int] = Field(default_factory=dict)
    explanation: str = Field(default="", max_length=4000)
    product_relevance_summary: str = Field(default="", max_length=2000)
    identity_status: Literal["provisional", "confirmed", "legacy_unknown"] = "provisional"
    processing_status: Literal["scored", "unprocessed"] = "scored"
    content_quality: str | None = Field(default=None, max_length=32)
    extraction_outcome: str | None = Field(default=None, max_length=80)

    @field_validator("component_scores")
    @classmethod
    def components_are_exact_integers(cls, value: dict[str, int]) -> dict[str, int]:
        _reject_non_integers(value)
        if any(item < 0 for item in value.values()):
            message = "component scores cannot be negative"
            raise ValueError(message)
        return value

    @model_validator(mode="after")
    def earned_points_fit_the_applicable_maximum(self) -> NewRunCompany:
        if self.processing_status == "unprocessed":
            if (
                self.qualification != "unprocessed"
                or self.score_earned is not None
                or self.score_applicable is not None
            ):
                message = "an unprocessed company has no score"
                raise ValueError(message)
            return self
        if self.qualification == "unprocessed":
            message = "a scored company cannot be unprocessed"
            raise ValueError(message)
        if self.score_earned is None or self.score_applicable is None:
            message = "a scored company needs both score fields"
            raise ValueError(message)
        if self.score_earned < 0 or self.score_applicable < 0:
            message = "scores cannot be negative"
            raise ValueError(message)
        if self.score_earned > self.score_applicable:
            message = "earned points cannot exceed the applicable maximum"
            raise ValueError(message)
        return self


class RunCompanyRecord(NewRunCompany):
    """A stored per-run company view."""


def normalize_domain(value: str) -> str:
    """Return a lowercase domain without a scheme or path."""
    candidate = value.strip().lower().rstrip(".")
    if "://" in candidate or "/" in candidate or "@" in candidate or candidate == "":
        message = "domain must be a bare hostname"
        raise ValueError(message)
    return candidate


def require_http_url(url: str) -> None:
    """Accept only http(s) URLs with a host."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or parts.hostname is None:
        message = "source URL must be http or https"
        raise ValueError(message)


def assert_verified_evidence(status: ClaimStatus, source_types: list[str]) -> None:
    """A verified claim cites page or procurement evidence, never a snippet."""
    if status != "verified":
        return
    if not source_types:
        message = "verified claim requires evidence"
        raise PersistenceError(message)
    if any(source == "search_snippet" for source in source_types):
        message = "search snippet cannot verify a claim"
        raise PersistenceError(message)


def _reject_non_integers(value: dict[str, int]) -> None:
    for item in value.values():
        if isinstance(item, bool) or not isinstance(item, int):
            message = "exact integer required"
            raise ValueError(message)
