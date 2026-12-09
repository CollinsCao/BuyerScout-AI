"""Typed contracts for product intelligence and industry packs."""

from __future__ import annotations

import hashlib
import json
import re
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

IDENTIFIER = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
MAX_SEARCH_QUERIES = 12

US_REGION_NAMES: dict[str, str] = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "DC": "District of Columbia",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
}


class Knowledge(StrEnum):
    """How a stored value relates to the operator's text."""

    PROVIDED = "provided"
    INFERRED = "inferred"
    UNKNOWN = "unknown"
    MISSING = "missing"


class GeographicConstraint(BaseModel):
    """United States targeting. Regions are optional postal abbreviations."""

    model_config = ConfigDict(extra="forbid")

    country: Literal["US"]
    regions: list[str] = Field(default_factory=list, max_length=51)

    @field_validator("regions")
    @classmethod
    def regions_are_known_and_unique(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            message = "regions must not contain duplicates"
            raise ValueError(message)
        unknown = [code for code in value if code not in US_REGION_NAMES]
        if unknown:
            message = "regions must be U.S. state or DC postal codes"
            raise ValueError(message)
        return value


class ProductInput(BaseModel):
    """Operator input for one product-intelligence request."""

    model_config = ConfigDict(extra="forbid")

    industry_id: str = Field(pattern=IDENTIFIER.pattern)
    product_description: str
    geography: GeographicConstraint
    buyer_categories: list[str] = Field(default_factory=list, max_length=20)
    characteristics: list[str] = Field(default_factory=list, max_length=20)
    exclusions: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("product_description")
    @classmethod
    def description_is_bounded(cls, value: str) -> str:
        stripped = value.strip()
        if not 20 <= len(stripped) <= 5000:
            message = "product_description must be 20 to 5000 characters"
            raise ValueError(message)
        return stripped

    @field_validator("buyer_categories", "characteristics", "exclusions")
    @classmethod
    def identifiers_are_stable(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            message = "identifiers must not contain duplicates"
            raise ValueError(message)
        for item in value:
            if IDENTIFIER.fullmatch(item) is None:
                message = "identifiers must be lowercase snake_case"
                raise ValueError(message)
        return value


class ProductAttribute(BaseModel):
    """One product fact, with an explicit knowledge state."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=IDENTIFIER.pattern)
    label: str = Field(min_length=1, max_length=120)
    value: str | None = Field(default=None, max_length=200)
    knowledge: Knowledge

    @model_validator(mode="after")
    def value_matches_knowledge(self) -> ProductAttribute:
        if self.knowledge in {Knowledge.MISSING, Knowledge.UNKNOWN} and self.value is not None:
            message = "missing and unknown attributes cannot carry a value"
            raise ValueError(message)
        if self.knowledge in {Knowledge.PROVIDED, Knowledge.INFERRED} and not self.value:
            message = "provided and inferred attributes require a value"
            raise ValueError(message)
        return self


class UseCase(BaseModel):
    """A use case that is either supported by the description or absent."""

    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1, max_length=300)
    knowledge: Knowledge


class Provenance(BaseModel):
    """Who produced a structure. Fixture output is never labeled as a live model."""

    model_config = ConfigDict(extra="forbid")

    extractor_kind: Literal["rule", "llm"]
    name: str
    version: str
    model: str | None = None
    prompt_version: str | None = None
    schema_version: str
    analysis_source: Literal["fake_provider", "fixture", "live_provider"]


class ProductProfile(BaseModel):
    """Structured understanding of the operator's product."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1"] = "1"
    industry_id: str
    category_id: str | None
    category_knowledge: Knowledge
    business_model: str | None
    business_model_knowledge: Knowledge
    attributes: list[ProductAttribute]
    use_cases: list[UseCase]
    assumptions: list[str]
    uncertainties: list[str]
    provenance: Provenance


class IdealCustomerProfile(BaseModel):
    """Buyer targeting derived from the operator's constraints and the pack."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1"] = "1"
    industry_id: str
    buyer_categories: list[str]
    geography: GeographicConstraint
    characteristics: list[str]
    exclusion_criteria: list[str]
    keywords: list[str]
    assumptions: list[str]
    uncertainties: list[str]
    provenance: Provenance


class SearchQuery(BaseModel):
    """One buyer-discovery or competitor-research query."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=300)
    purpose: Literal["buyer_discovery", "competitor_research"]
    intent: str = Field(default="role_search", min_length=1, max_length=80)
    rationale: str = Field(default="", max_length=300)


class SearchPlan(BaseModel):
    """Deduplicated queries inside the run budget."""

    model_config = ConfigDict(extra="forbid")

    queries: list[SearchQuery] = Field(max_length=MAX_SEARCH_QUERIES)
    duplicate_queries_removed: int = Field(ge=0)
    truncated: bool

    @model_validator(mode="after")
    def queries_are_unique(self) -> SearchPlan:
        normalized = [_normalize_query(query.text) for query in self.queries]
        if len(normalized) != len(set(normalized)):
            message = "search queries must be unique"
            raise ValueError(message)
        return self


class TargetingResult(BaseModel):
    """Offline product intelligence. analysis_source identifies the provider."""

    model_config = ConfigDict(extra="forbid")

    analysis_source: Literal["fake_provider", "fixture", "live_provider"]
    industry_id: str
    industry_pack_version: int
    industry_pack_hash: str
    product_profile: ProductProfile
    ideal_customer_profile: IdealCustomerProfile
    search_plan: SearchPlan


class ProductCategory(BaseModel):
    """A pack category and the terms that may support it."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=IDENTIFIER.pattern)
    label: str = Field(min_length=1, max_length=120)
    terms: list[str] = Field(min_length=1)


class BuyerRole(BaseModel):
    """A commercial role. buyer_compatible roles are eligible buyer targets."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=IDENTIFIER.pattern)
    label: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    buyer_compatible: bool


class CharacteristicDefinition(BaseModel):
    """An optional company characteristic id. It does not score in this phase."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=IDENTIFIER.pattern)
    label: str = Field(min_length=1, max_length=160)


class QueryTemplate(BaseModel):
    """A pack template. Placeholders are product, role, and geography."""

    model_config = ConfigDict(extra="forbid")

    purpose: Literal["buyer_discovery", "competitor_research"]
    text: str = Field(min_length=1, max_length=300)
    intent: str = Field(default="role_search", min_length=1, max_length=80)
    rationale: str = Field(default="", max_length=300)

    @field_validator("text")
    @classmethod
    def placeholders_are_known(cls, value: str) -> str:
        found = set(re.findall(r"{(\w+)}", value))
        if not found <= {"product", "role", "geography"}:
            message = "query templates may only use product, role, and geography"
            raise ValueError(message)
        return value


class SearchConfiguration(BaseModel):
    """Query templates, negative keywords, and the pack query ceiling."""

    model_config = ConfigDict(extra="forbid")

    query_templates: list[QueryTemplate] = Field(min_length=1)
    negative_keywords: list[str] = Field(min_length=1)
    max_queries: int = Field(ge=1, le=MAX_SEARCH_QUERIES)


class ExclusionRule(BaseModel):
    """A pack exclusion. Matching text is not a buyer query."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=IDENTIFIER.pattern)
    description: str = Field(min_length=1, max_length=300)


class ScoringWeights(BaseModel):
    """Component maximums. The ranking engine reads these values from the pack."""

    model_config = ConfigDict(extra="forbid")

    product_relevance: int = Field(ge=0, le=100)
    buyer_role_compatibility: int = Field(ge=0, le=100)
    geographic_relevance: int = Field(ge=0, le=100)
    commercial_fit: int = Field(ge=0, le=100)
    buying_signal_strength: int = Field(ge=0, le=100)
    evidence_quality: int = Field(ge=0, le=100)


class ScoringConfiguration(BaseModel):
    """Weights and the qualification threshold loaded by a later ranking engine."""

    model_config = ConfigDict(extra="forbid")

    weights: ScoringWeights
    qualification_threshold: int = Field(ge=0, le=100)


class EvidenceRequirements(BaseModel):
    """Evidence rules stored with the pack. Missing evidence cannot add points."""

    model_config = ConfigDict(extra="forbid")

    verified_source_types: list[Literal["page_extract", "procurement_notice"]] = Field(min_length=1)
    snippet_can_verify: Literal[False]
    missing_evidence_points: Literal[0]


class FreshnessPolicy(BaseModel):
    """Re-verification policy. The interval does not expire evidence."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    reverify_after_days: int = Field(ge=1)
    expires: Literal[False]


class IndustryPack(BaseModel):
    """Versioned industry configuration. The loader rejects unknown fields."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=IDENTIFIER.pattern)
    display_name: str = Field(min_length=1, max_length=160)
    version: int = Field(ge=1)
    product_categories: list[ProductCategory] = Field(min_length=1)
    roles: list[BuyerRole] = Field(min_length=1)
    characteristics: list[CharacteristicDefinition]
    terminology: list[str] = Field(min_length=1)
    search: SearchConfiguration
    exclusions: list[ExclusionRule] = Field(min_length=1)
    scoring: ScoringConfiguration
    evidence_requirements: EvidenceRequirements
    freshness_policy: FreshnessPolicy

    @property
    def content_hash(self) -> str:
        """Stable hash of the validated pack document."""
        encoded = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return hashlib.sha256(encoded).hexdigest()

    @model_validator(mode="after")
    def identifiers_are_unique(self) -> IndustryPack:
        _require_unique("role", [role.id for role in self.roles])
        _require_unique("category", [category.id for category in self.product_categories])
        _require_unique("characteristic", [item.id for item in self.characteristics])
        _require_unique("exclusion", [item.id for item in self.exclusions])
        return self


def _require_unique(label: str, values: list[str]) -> None:
    if len(values) != len(set(values)):
        message = f"duplicate {label} id"
        raise ValueError(message)


def _normalize_query(text: str) -> str:
    return " ".join(text.casefold().split())
