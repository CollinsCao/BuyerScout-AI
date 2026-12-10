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
    "market outlook",
    "market size",
    "market forecast",
    "industry statistics",
    "industry statistic",
)
_DISCOVERY = (
    "import data",
    "top importing countries",
    "top exporting countries",
    "supplier directory",
    "company directory",
    "trade directory",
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
_LISTICLE = re.compile(
    r"(?:\(revealed\)|\b(?:listicle|roundup|our picks)\b|\b(?:top|best|the)\s+\d+\b)",
    re.IGNORECASE,
)
_CATEGORY = re.compile(
    r"^(?:major|luxury|commercial|residential|premium|consumer|household|industrial|"
    r"professional|home|kitchen|small|large) "
    r"(?:appliances|equipment|products|goods|supplies|machinery|machines)$",
    re.IGNORECASE,
)
_LIST_MARKER = re.compile(r"(?m)^\s*\d+[\).:\-]*\s*")
_FUSED_MARKER = re.compile(r"\b\d+(?=[A-Z])")
_LEADING_MARKER = re.compile(r"^[\d]+[\).:\-]*\s*")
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
        return "contextual_source", "market report, forecast, or industry statistics"
    if any(marker in text for marker in _DISCOVERY):
        return "discovery_source", "directory or trade-data language"
    if any(marker in text for marker in _BUYER):
        return "potential_buyer_website", "commercial organization language"
    if _LISTICLE.search(text):
        return "contextual_source", "product roundup or listicle"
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
    names, _notes = _names_and_notes(title, snippet)
    return names


def name_normalization_notes(title: str, snippet: str = "") -> list[str]:
    """Return provisional notes when directory text was normalized.

    The original title and snippet are not rewritten. A note does not confirm
    the organization or supply a domain.
    """
    _names, notes = _names_and_notes(title, snippet)
    return notes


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
    if len(name) < 3 or len(name) > 80 or _GENERIC.match(name) or _CATEGORY.match(name):
        return False
    return len(name.split()) >= 2


def _names_and_notes(title: str, snippet: str) -> tuple[list[str], list[str]]:
    text = f"{title}\n{snippet}" if snippet else title
    if _INJECTION.search(text):
        return [], []
    found: list[str] = []
    notes: list[str] = []
    seen_raw: set[str] = set()
    flattened = _strip_list_markers(text)
    sources = (text,) if flattened == text else (text, flattened)
    for source in sources:
        for pattern in (_LABEL, _ORG):
            for match in pattern.finditer(source):
                raw = " ".join(match.group(1).split()).strip(" -;,.")
                key = raw.casefold()
                if key in seen_raw:
                    continue
                seen_raw.add(key)
                normalized, original = _prepare_name(raw)
                if not normalized or normalized.casefold() in {item.casefold() for item in found}:
                    continue
                found.append(normalized[:80])
                if original:
                    notes.append(f"Provisional normalization of '{original}' to '{normalized}'.")
                if len(found) >= _MAX_NAMES:
                    return found, notes
    return found, notes


def _strip_list_markers(text: str) -> str:
    stripped = _LIST_MARKER.sub("", text)
    return _FUSED_MARKER.sub("", stripped)


def _prepare_name(name: str) -> tuple[str, str | None]:
    """Return a provisional name and the raw form when list text was changed."""
    cleaned = _LEADING_MARKER.sub("", name).strip()
    changed = cleaned != name
    tokens: list[str] = []
    for token in cleaned.split():
        if len(token) >= 4 and token[0].isupper() and token[1].isupper() and token[2].islower():
            tokens.append(token[1:])
            changed = True
        else:
            tokens.append(token)
    normalized = " ".join(tokens).strip(" -;,.")
    if not _acceptable_name(normalized):
        return "", None
    if changed:
        return normalized, name
    return normalized, None
