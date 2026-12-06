"""Parse fixture markers and drop facts that are not in the source text."""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_URL = re.compile(r"https?://[^\s<>\"']+")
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
    roles: list[str] = Field(default_factory=list)
    us_presence: Presence = "missing"
    regions: list[str] = Field(default_factory=list)
    product_attributes: list[str] = Field(default_factory=list)
    characteristics: list[str] = Field(default_factory=list)
    signals: list[SignalFact] = Field(default_factory=list)


class CandidateExtraction(BaseModel):
    """URLs proposed from a search response."""

    model_config = ConfigDict(extra="forbid")

    urls: list[str] = Field(default_factory=list)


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
            if role and role not in roles:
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
    """Drop any model value that is not a substring of the fetched document."""
    kept_roles = [role for role in facts.roles if role in document]
    kept_attributes = [item for item in facts.product_attributes if item in document]
    kept_characteristics = [item for item in facts.characteristics if item in document]
    kept_regions = [item for item in facts.regions if item in document]
    kept_signals = [item for item in facts.signals if item.summary in document]
    name = facts.canonical_name if facts.canonical_name and facts.canonical_name in document else ""
    presence: Presence = "missing"
    if facts.us_presence != "missing" and facts.us_presence in document:
        presence = facts.us_presence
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
    if "contradicted" in values or ("verified" in values and "not_found" in values):
        return "contradicted"
    if "not_found" in values:
        return "not_found"
    if "verified" in values:
        return "verified"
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
