"""SQLAlchemy tables for the architecture data model.

Column names follow section 7 of the architecture. No table encodes an
industry. Scores are integers. Normalized score is `score_earned` over
`score_applicable`.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

_RUN_STATUS = (
    "status IN ('queued', 'running', 'completed', 'completed_partial', 'failed', 'cancelled')"
)
_PROVIDER_MODE = "provider_mode IN ('fake', 'demo', 'live')"
_PRESENCE = "us_presence IS NULL OR us_presence IN ('verified', 'not_found', 'contradicted')"
_SOURCE = "source_type IN ('search_snippet', 'page_extract', 'procurement_notice')"
_CLAIM_TYPE = (
    "claim_type IN ('legal_name', 'website', 'us_presence', 'business_description', "
    "'geographic_coverage', 'product_or_service', 'public_contact', 'product_relevance')"
)
_CLAIM_STATUS = "status IN ('verified', 'inferred', 'unverified', 'contradicted')"
_ROLE_STATUS = "status IN ('verified', 'inferred')"
_QUALIFICATION = "qualification IN ('qualified', 'unqualified', 'rejected', 'unprocessed')"
_PROCESSING = "processing_status IN ('scored', 'unprocessed')"
_SCORE = (
    "(processing_status = 'scored' AND qualification IN ('qualified', 'unqualified', 'rejected') "
    "AND score_earned IS NOT NULL AND score_applicable IS NOT NULL "
    "AND score_earned >= 0 AND score_applicable >= 0 AND score_earned <= score_applicable) "
    "OR (processing_status = 'unprocessed' AND qualification = 'unprocessed' "
    "AND score_earned IS NULL AND score_applicable IS NULL)"
)
_CONTENT = (
    "content_quality IS NULL OR content_quality IN "
    "('substantive', 'boilerplate', 'insufficient', 'unassessed')"
)
_EVIDENCE_CONTENT = (
    "content_quality IN ('substantive', 'boilerplate', 'insufficient', 'unassessed')"
)
_IDENTITY = "identity_status IN ('provisional', 'confirmed', 'legacy_unknown')"
_SOURCE_CLASS = (
    "source_class IN ('potential_buyer_website', 'discovery_source', 'contextual_source', "
    "'irrelevant_source', 'unknown_source')"
)
_DISCOVERY_OUTCOME = "outcome IN ('unresolved', 'rejected', 'resolved')"
_SIGNAL = (
    "signal_type IN ('procurement_opportunity', 'request_for_proposal', 'new_facility', "
    "'infrastructure_expansion', 'product_portfolio_expansion', 'technology_upgrade')"
)
_DIRECTNESS = "directness IN ('direct', 'indirect', 'inferred')"
_STRENGTH = "strength IN ('low', 'medium', 'high')"
_CONTACT = "kind IN ('contact_page_url', 'generic_phone', 'generic_inbox')"


class Base(DeclarativeBase):
    """Shared metadata for the persistence tables."""


class ResearchRunRow(Base):
    """One research run, including the pack version and hash it used."""

    __tablename__ = "research_runs"
    __table_args__ = (
        CheckConstraint(_RUN_STATUS, name="ck_research_runs_status"),
        CheckConstraint(_PROVIDER_MODE, name="ck_research_runs_provider_mode"),
        UniqueConstraint("idempotency_key", name="uq_research_runs_idempotency_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    industry_id: Mapped[str] = mapped_column(String(80))
    industry_pack_version: Mapped[int] = mapped_column(Integer)
    industry_pack_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    input_payload: Mapped[dict[str, str]] = mapped_column(JSONB)
    stop_reason: Mapped[str | None] = mapped_column(String(80))
    error_code: Mapped[str | None] = mapped_column(String(80))
    budgets: Mapped[dict[str, int]] = mapped_column(JSONB)
    usage: Mapped[dict[str, int]] = mapped_column(JSONB)
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    progress_stage: Mapped[str | None] = mapped_column(String(40))
    provider_mode: Mapped[str] = mapped_column(String(16), default="fake")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductProfileRow(Base):
    """One product profile for a run."""

    __tablename__ = "product_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        unique=True,
    )
    schema_version: Mapped[str] = mapped_column(String(40))
    attributes: Mapped[list[str]] = mapped_column(JSONB)
    use_cases: Mapped[list[str]] = mapped_column(JSONB)
    target_industries: Mapped[list[str]] = mapped_column(JSONB)
    commercial_requirements: Mapped[list[str]] = mapped_column(JSONB)
    provenance: Mapped[dict[str, str | None]] = mapped_column(JSONB)


class IdealCustomerProfileRow(Base):
    """One ideal customer profile for a run."""

    __tablename__ = "ideal_customer_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        unique=True,
    )
    buyer_categories: Mapped[list[str]] = mapped_column(JSONB)
    geography: Mapped[dict[str, str]] = mapped_column(JSONB)
    industries: Mapped[list[str]] = mapped_column(JSONB)
    characteristics: Mapped[list[str]] = mapped_column(JSONB)
    keywords: Mapped[list[str]] = mapped_column(JSONB)
    exclusion_criteria: Mapped[list[str]] = mapped_column(JSONB)
    provenance: Mapped[dict[str, str | None]] = mapped_column(JSONB)


class SearchQueryRow(Base):
    """A query issued during one run iteration."""

    __tablename__ = "search_queries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        index=True,
    )
    iteration: Mapped[int] = mapped_column(Integer)
    query_text: Mapped[str] = mapped_column(Text)
    intent: Mapped[str] = mapped_column(
        String(80),
        default="role_search",
        server_default="role_search",
    )
    rationale: Mapped[str] = mapped_column(Text, default="", server_default="")


class SearchResultRow(Base):
    """A provider result. A snippet is not verifying evidence."""

    __tablename__ = "search_results"
    __table_args__ = (CheckConstraint(_SOURCE_CLASS, name="ck_search_results_source_class"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    query_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("search_queries.id", ondelete="RESTRICT"),
        index=True,
    )
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    snippet: Mapped[str] = mapped_column(Text)
    rank: Mapped[int | None] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(80))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_class: Mapped[str] = mapped_column(
        String(40),
        default="unknown_source",
        server_default="unknown_source",
    )


class CompanyRow(Base):
    """A stable company identity. The domain is an attribute, not the key."""

    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(_PRESENCE, name="ck_companies_us_presence"),
        UniqueConstraint("canonical_domain", name="uq_companies_canonical_domain"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    canonical_name: Mapped[str] = mapped_column(Text)
    canonical_domain: Mapped[str | None] = mapped_column(String(253))
    alternative_names: Mapped[list[str]] = mapped_column(ARRAY(Text))
    alternative_domains: Mapped[list[str]] = mapped_column(ARRAY(Text))
    parent_company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
    )
    website_url: Mapped[str | None] = mapped_column(Text)
    us_presence: Mapped[str | None] = mapped_column(String(32))
    description: Mapped[str | None] = mapped_column(Text)
    geographies: Mapped[list[str]] = mapped_column(JSONB)
    products_and_services: Mapped[list[str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RunCompanyRow(Base):
    """Qualification and integer score components for one company in one run."""

    __tablename__ = "run_companies"
    __table_args__ = (
        CheckConstraint(_QUALIFICATION, name="ck_run_companies_qualification"),
        CheckConstraint(_IDENTITY, name="ck_run_companies_identity_status"),
        CheckConstraint(_PROCESSING, name="ck_run_companies_processing_status"),
        CheckConstraint(_SCORE, name="ck_run_companies_score"),
        CheckConstraint(_CONTENT, name="ck_run_companies_content_quality"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    qualification: Mapped[str] = mapped_column(String(32))
    score_earned: Mapped[int | None] = mapped_column(Integer, nullable=True)
    score_applicable: Mapped[int | None] = mapped_column(Integer, nullable=True)
    component_scores: Mapped[dict[str, int]] = mapped_column(JSONB)
    explanation: Mapped[str] = mapped_column(Text)
    product_relevance_summary: Mapped[str] = mapped_column(Text)
    identity_status: Mapped[str] = mapped_column(
        String(32),
        default="provisional",
        server_default="provisional",
    )
    processing_status: Mapped[str] = mapped_column(
        String(32),
        default="scored",
        server_default="scored",
    )
    content_quality: Mapped[str | None] = mapped_column(String(32))
    extraction_outcome: Mapped[str | None] = mapped_column(String(80))


class EvidenceRow(Base):
    """A sourced excerpt. Timestamps are stored and are not inferred on read."""

    __tablename__ = "evidence"
    __table_args__ = (
        CheckConstraint(_SOURCE, name="ck_evidence_source_type"),
        CheckConstraint(_EVIDENCE_CONTENT, name="ck_evidence_content_quality"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        index=True,
    )
    url: Mapped[str] = mapped_column(Text)
    registrable_domain: Mapped[str] = mapped_column(String(253))
    source_type: Mapped[str] = mapped_column(String(32))
    published_at: Mapped[date | None] = mapped_column(Date)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    freshness_policy: Mapped[str] = mapped_column(String(80))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    excerpt: Mapped[str] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(80))
    byte_length: Mapped[int | None] = mapped_column(Integer)
    content_quality: Mapped[str] = mapped_column(
        String(32),
        default="unassessed",
        server_default="unassessed",
    )


class ClaimRow(Base):
    """A company claim and its verification status."""

    __tablename__ = "claims"
    __table_args__ = (
        CheckConstraint(_CLAIM_TYPE, name="ck_claims_claim_type"),
        CheckConstraint(_CLAIM_STATUS, name="ck_claims_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        index=True,
    )
    claim_type: Mapped[str] = mapped_column(String(40))
    value: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32))
    provenance: Mapped[dict[str, str | None]] = mapped_column(JSONB)


class ClaimEvidenceRow(Base):
    """Evidence cited by a claim."""

    __tablename__ = "claim_evidence"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("claims.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("evidence.id", ondelete="RESTRICT"),
        primary_key=True,
    )


class PublicContactRow(Base):
    """A generic public contact value copied from a fetched source."""

    __tablename__ = "public_contacts"
    __table_args__ = (CheckConstraint(_CONTACT, name="ck_public_contacts_kind"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(40))
    value: Mapped[str] = mapped_column(Text)
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("evidence.id", ondelete="RESTRICT"),
    )


class CompanyRoleRow(Base):
    """One role assignment. A company may have several roles in a run."""

    __tablename__ = "company_roles"
    __table_args__ = (
        CheckConstraint(_ROLE_STATUS, name="ck_company_roles_status"),
        UniqueConstraint("run_id", "company_id", "role", name="uq_company_roles_run_company_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        index=True,
    )
    role: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    provenance: Mapped[dict[str, str | None]] = mapped_column(JSONB)


class RoleEvidenceRow(Base):
    """Evidence cited by a role assignment."""

    __tablename__ = "role_evidence"

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company_roles.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("evidence.id", ondelete="RESTRICT"),
        primary_key=True,
    )


class BuyingSignalRow(Base):
    """A buying signal attached to one piece of evidence."""

    __tablename__ = "buying_signals"
    __table_args__ = (
        CheckConstraint(_SIGNAL, name="ck_buying_signals_signal_type"),
        CheckConstraint(_DIRECTNESS, name="ck_buying_signals_directness"),
        CheckConstraint(_STRENGTH, name="ck_buying_signals_strength"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        index=True,
    )
    signal_type: Mapped[str] = mapped_column(String(64))
    directness: Mapped[str] = mapped_column(String(16))
    strength: Mapped[str] = mapped_column(String(16))
    source_date: Mapped[date | None] = mapped_column(Date)
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("evidence.id", ondelete="RESTRICT"),
        index=True,
    )
    summary: Mapped[str] = mapped_column(Text)


class CheckpointRow(Base):
    """An idempotent workflow checkpoint of ids, not page bodies."""

    __tablename__ = "checkpoints"
    __table_args__ = (UniqueConstraint("run_id", "sequence", name="uq_checkpoints_run_sequence"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
    )
    node_name: Mapped[str] = mapped_column(String(80))
    sequence: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict[str, str]] = mapped_column(JSONB)


class DiscoveryRecordRow(Base):
    """A publisher or named lead that is not yet a confirmed company."""

    __tablename__ = "discovery_records"
    __table_args__ = (
        CheckConstraint(_SOURCE_CLASS, name="ck_discovery_records_source_class"),
        CheckConstraint(_DISCOVERY_OUTCOME, name="ck_discovery_records_outcome"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        index=True,
    )
    source_url: Mapped[str] = mapped_column(Text)
    publisher_domain: Mapped[str] = mapped_column(String(253))
    source_class: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(Text)
    lead_name: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(Text)


class FetchAttemptRow(Base):
    """A sanitized page-retrieval failure. Headers and bodies are not stored."""

    __tablename__ = "fetch_attempts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="RESTRICT"),
        index=True,
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
    )
    url: Mapped[str] = mapped_column(Text)
    error_category: Mapped[str] = mapped_column(String(80))
    http_status: Mapped[int | None] = mapped_column(Integer)
    robots_outcome: Mapped[str] = mapped_column(String(32))
    redirect_outcome: Mapped[str] = mapped_column(String(32))
    attempt_count: Mapped[int] = mapped_column(Integer)
    elapsed_ms: Mapped[int] = mapped_column(Integer)
    retryable: Mapped[bool] = mapped_column(Boolean)
