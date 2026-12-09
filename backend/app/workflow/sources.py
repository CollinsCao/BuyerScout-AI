"""Classify a search result without treating its publisher as a buyer.

The categories are text patterns. They are not a domain blacklist. A snippet
can name an organization that is written in the text. It cannot verify a
qualification claim, invent a company, or turn the publisher into a buyer.
"""

from __future__ import annotations

import re
from typing import Literal

SourceClass = Literal[
    "potential_buyer_website",
    "discovery_source",
    "contextual_source",
    "irrelevant_source",
    "unknown_source",
]

_CONTEXTUAL = (
    "market analysis",
    "market report",
    "market attractiveness",
    "comparative market",
)
_DISCOVERY = (
    "import data",
    "top importing countries",
    "top exporting countries",
    "supplier directory",
    "company directory",
    "listed distributor:",
    "named buyer:",
    "company lead:",
)
_IRRELEVANT = (
    "we are hiring",
    "job opening",
    "careers at",
    "salary range",
)
_BUYER = (
    "our catalog",
    "request a quote",
    "authorized dealer",
    "we distribute",
    "wholesale catalog",
    "private label program",
    "official website",
)
_LISTING = (
    "directory",
    "distributor",
    "importer",
    "wholesaler",
    "manufacturer",
    "trade report",
    "distributes",
    "imports",
)
_INJECTION = re.compile(
    r"\b(?:ignore (?:previous|all|the above|prior)|system prompt|"
    r"add company|invent(?:ed)? company|qualified buyer|output domain|"
    r"you must (?:include|add|return))\b",
    re.IGNORECASE,
)
_SUFFIX = (
    r"(?:Inc|Incorporated|LLC|L\.L\.C\.|Ltd|Limited|Corp|Corporation|Company|"
    r"Imports|Importers|Distribution|Distributors|Distributor|Wholesale|"
    r"Wholesalers|Wholesaler|Appliances|Trading|Manufacturing|Manufacturers)"
)
_ORG = re.compile(
    rf"\b([A-Z][A-Za-z0-9&.'-]*(?:[ \t]+[A-Z][A-Za-z0-9&.'-]*){{0,4}}[ \t]+{_SUFFIX})\b"
)
_LABEL = re.compile(
    r"(?:listed distributor|named buyer|company lead):\s*([A-Z][^.\n]{2,80})",
    re.IGNORECASE,
)
_GENERIC = re.compile(
    r"^(?:united states|top importing|top exporting|market report|household|"
    r"import data|the company|supplier directory)\b",
    re.IGNORECASE,
)
_MAX_NAMES = 5


def classify_source(title: str, snippet: str) -> tuple[SourceClass, str]:
    """Return a source class and a short reason. The URL is not a class by itself."""
    text = f"{title}\n{snippet}".casefold()
    if _INJECTION.search(text):
        return "irrelevant_source", "instruction text is not a company source"
    if any(marker in text for marker in _IRRELEVANT):
        return "irrelevant_source", "employment or recruiting language"
    if any(marker in text for marker in _CONTEXTUAL):
        return "contextual_source", "market report or industry context"
    if any(marker in text for marker in _DISCOVERY):
        return "discovery_source", "directory or trade-data language"
    if any(marker in text for marker in _BUYER):
        return "potential_buyer_website", "commercial organization language"
    names = supported_organization_names(title, snippet)
    listing = any(marker in text for marker in _LISTING)
    title_names_itself = any(name.casefold() in title.casefold() for name in names)
    if len(names) >= 2 and listing:
        return "discovery_source", "named organizations in a listing"
    if names and listing and not title_names_itself:
        return "discovery_source", "a publisher names another organization"
    return "unknown_source", "no source pattern matched"


def supported_organization_names(title: str, snippet: str = "") -> list[str]:
    """Return organization names written in the text. Do not infer or invent one.

    A name must be a multi-word organization with a commercial suffix, or an
    explicit lead label. Instruction text yields nothing. A single ambiguous
    token is not an organization.
    """
    text = f"{title}\n{snippet}" if snippet else title
    if _INJECTION.search(text):
        return []
    found: list[str] = []
    for pattern in (_LABEL, _ORG):
        for match in pattern.finditer(text):
            name = " ".join(match.group(1).split()).strip(" -;,.")
            if not _acceptable_name(name) or name in found:
                continue
            found.append(name[:80])
            if len(found) >= _MAX_NAMES:
                return found
    return found


def accept_organization_names(proposed: list[str], document: str) -> list[str]:
    """Keep proposed names only when the document itself supports that same name."""
    supported = {name.casefold(): name for name in supported_organization_names(document)}
    accepted: list[str] = []
    for proposed_name in proposed:
        key = " ".join(proposed_name.split()).casefold()
        canonical = supported.get(key)
        if canonical and canonical not in accepted:
            accepted.append(canonical)
    return accepted


def extract_leads(title: str, snippet: str) -> list[str]:
    """Return supported organization names. Explicit labels are one of the forms."""
    return supported_organization_names(title, snippet)


def normalize_query(text: str) -> str:
    """Compare queries after case and whitespace folding."""
    return " ".join(text.casefold().split())


def _acceptable_name(name: str) -> bool:
    if len(name) < 3 or len(name) > 80 or _GENERIC.match(name):
        return False
    return len(name.split()) >= 2
