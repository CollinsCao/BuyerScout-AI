"""Parse fixture markers and drop facts that are not in the source text."""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_URL = re.compile(r"https?://[^\s<>\"']+")
_NEGATED_PREFIX = re.compile(
    r"(?:^|[^A-Za-z0-9])(?:not|no|never|without|un|n't)\s*(?:an?\s+|the\s+)?$",
    re.IGNORECASE,
)
_SIGNAL_TYPES = frozenset(
    {
        "procurement_opportunity",
        "request_for_proposal",
        "new_facility",
        "infrastructure_expansion",
        "product_portfolio_expansion",
        "technology_upgrade",
    }
)
Presence = Literal["verified", "not_found", "contradicted", "missing"]
Directness = Literal["direct", "indirect", "inferred"]


class CitedText(BaseModel):
    """A normalized value and the page excerpt that supports it."""

    model_config = ConfigDict(extra="forbid")

    value: str = ""
    excerpt: str = ""


class CitedRole(BaseModel):
    """A pack role id and the page excerpt that supports it."""

    model_config = ConfigDict(extra="forbid")

    role_id: str = ""
    excerpt: str = ""


class SignalFact(BaseModel):
    """A buying signal copied from a source line."""

    model_config = ConfigDict(extra="forbid")

    directness: Directness
    signal_type: Literal[
        "procurement_opportunity",
        "request_for_proposal",
        "new_facility",
        "infrastructure_expansion",
        "product_portfolio_expansion",
        "technology_upgrade",
    ]
    source_date: str | None = None
    summary: str = Field(min_length=1, max_length=1000)


class CompanyExtraction(BaseModel):
    """Structured facts. The workflow still checks each value against the page."""

    model_config = ConfigDict(extra="forbid")

    canonical_name: str = ""
    name_excerpt: str = ""
    roles: list[str] = Field(default_factory=list)
    role_evidence: list[CitedRole] = Field(default_factory=list)
    us_presence: Presence = "missing"
    presence_excerpt: str = ""
    regions: list[str] = Field(default_factory=list)
    region_evidence: list[CitedText] = Field(default_factory=list)
    product_attributes: list[str] = Field(default_factory=list)
    attribute_evidence: list[CitedText] = Field(default_factory=list)
    characteristics: list[str] = Field(default_factory=list)
    characteristic_evidence: list[CitedText] = Field(default_factory=list)
    signals: list[SignalFact] = Field(default_factory=list)


class CandidateExtraction(BaseModel):
    """URLs and organization names proposed from a search response.

    Names are optional. The workflow keeps a name only when the same document
    supports it. This schema does not assign a score or a qualification.
    """

    model_config = ConfigDict(extra="forbid")

    urls: list[str] = Field(default_factory=list)
    organization_names: list[str] = Field(default_factory=list)


def urls_in_text(document: str) -> list[str]:
    """Return http(s) URLs that appear in the text, in order, without duplicates."""
    found: list[str] = []
    seen: set[str] = set()
    for match in _URL.findall(document):
        if match not in seen:
            seen.add(match)
            found.append(match)
    return found


def provider_urls(proposed: list[str], returned: set[str]) -> list[str]:
    """Keep proposed URLs that the search provider actually returned."""
    accepted: list[str] = []
    seen: set[str] = set()
    for url in proposed:
        if url in returned and url not in seen:
            seen.add(url)
            accepted.append(url)
    return accepted


def extract_company_facts(document: str) -> CompanyExtraction:
    """Read labeled lines. A value is kept only when that line is in the document."""
    roles: list[str] = []
    attributes: list[str] = []
    characteristics: list[str] = []
    regions: list[str] = []
    signals: list[SignalFact] = []
    name = ""
    presence_values: list[str] = []
    for raw_line in document.splitlines():
        line = raw_line.strip()
        if line.startswith("company-name:"):
            name = line.removeprefix("company-name:").strip()[:300]
        elif line.startswith("buyer-role:"):
            role = line.removeprefix("buyer-role:").strip()
            if role and not _is_negative_label(role) and role not in roles:
                roles.append(role)
        elif line.startswith("us-presence:"):
            presence_values.append(line.removeprefix("us-presence:").strip())
        elif line.startswith("region:"):
            region = line.removeprefix("region:").strip()
            if region and region not in regions:
                regions.append(region)
        elif line.startswith("product-attribute:"):
            attribute = line.removeprefix("product-attribute:").strip()
            if attribute and attribute not in attributes:
                attributes.append(attribute)
        elif line.startswith("characteristic:"):
            characteristic = line.removeprefix("characteristic:").strip()
            if characteristic and characteristic not in characteristics:
                characteristics.append(characteristic)
        elif line.startswith("buying-signal:"):
            signal = _signal(line.removeprefix("buying-signal:").strip(), document)
            if signal is not None:
                signals.append(signal)
    return CompanyExtraction(
        canonical_name=name,
        roles=roles,
        us_presence=_presence(presence_values),
        regions=regions,
        product_attributes=attributes,
        characteristics=characteristics,
        signals=signals,
    )


def facts_are_supported(facts: CompanyExtraction, document: str) -> CompanyExtraction:
    """Drop any model value that is not an unnegated substring of the document."""
    kept_roles = [role for role in facts.roles if _unnegated(role, document)]
    kept_attributes = [item for item in facts.product_attributes if _unnegated(item, document)]
    kept_characteristics = [item for item in facts.characteristics if _unnegated(item, document)]
    kept_regions = [item for item in facts.regions if _unnegated(item, document)]
    kept_signals = [item for item in facts.signals if _unnegated(item.summary, document)]
    name = facts.canonical_name if _unnegated(facts.canonical_name, document) else ""
    presence = _supported_presence(facts.us_presence, document)
    return CompanyExtraction(
        canonical_name=name,
        roles=kept_roles,
        us_presence=presence,
        regions=kept_regions,
        product_attributes=kept_attributes,
        characteristics=kept_characteristics,
        signals=kept_signals,
    )


def _presence(values: list[str]) -> Presence:
    normalized: list[str] = []
    for value in values:
        folded = value.casefold().strip()
        if folded in {"verified", "not_found", "contradicted"}:
            normalized.append(folded)
        elif _is_negative_label(folded) or folded == "unverified":
            normalized.append("negated")
    if "contradicted" in normalized or (
        "verified" in normalized and ("not_found" in normalized or "negated" in normalized)
    ):
        return "contradicted"
    if "negated" in normalized:
        return "contradicted"
    if "not_found" in normalized:
        return "not_found"
    if "verified" in normalized:
        return "verified"
    return "missing"


def _is_negative_label(value: str) -> bool:
    folded = value.casefold().strip()
    return folded.startswith(("not ", "no ", "never ", "without ", "unverified"))


def _unnegated(value: str, document: str) -> bool:
    if not value:
        return False
    start = 0
    while True:
        index = document.find(value, start)
        if index < 0:
            return False
        prefix = document[max(0, index - 24) : index]
        if _NEGATED_PREFIX.search(prefix) is None:
            return True
        start = index + len(value)
    return False


def _has_negated(value: str, document: str) -> bool:
    start = 0
    while True:
        index = document.find(value, start)
        if index < 0:
            return False
        prefix = document[max(0, index - 24) : index]
        if _NEGATED_PREFIX.search(prefix) is not None:
            return True
        start = index + len(value)
    return False


def _supported_presence(value: Presence, document: str) -> Presence:
    if value == "missing":
        return "missing"
    if value == "verified":
        return "verified" if _unnegated("verified", document) else "missing"
    if value == "not_found":
        return "not_found" if _unnegated("not_found", document) else "missing"
    if _unnegated("contradicted", document):
        return "contradicted"
    verified = _unnegated("verified", document)
    not_found = _unnegated("not_found", document)
    if verified and (not_found or _has_negated("verified", document)):
        return "contradicted"
    if _has_negated("verified", document):
        return "contradicted"
    if not_found:
        return "not_found"
    return "missing"


def _signal(body: str, document: str) -> SignalFact | None:
    parts = [part.strip() for part in body.split("|")]
    if len(parts) != 4:
        return None
    directness, source_date, signal_type, summary = parts
    if directness not in {"direct", "indirect", "inferred"}:
        return None
    if signal_type not in _SIGNAL_TYPES or summary not in document:
        return None
    parsed_date: str | None = None
    if source_date:
        try:
            parsed_date = date.fromisoformat(source_date).isoformat()
        except ValueError:
            if directness == "direct":
                return None
    elif directness == "direct":
        return None
    return SignalFact.model_validate(
        {
            "directness": directness,
            "signal_type": signal_type,
            "source_date": parsed_date,
            "summary": summary,
        }
    )
