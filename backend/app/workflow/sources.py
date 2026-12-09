"""Classify a search result without treating its publisher as a buyer.

The categories are text patterns. They are not a domain blacklist. A snippet
can justify discovery of a named lead. It cannot verify a qualification claim.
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
_LEAD = re.compile(
    r"(?:listed distributor|named buyer|company lead):\s*([A-Z][^.\n]{2,80})",
    re.IGNORECASE,
)


def classify_source(title: str, snippet: str) -> tuple[SourceClass, str]:
    """Return a source class and a short reason. The URL is not a class by itself."""
    text = f"{title}\n{snippet}".casefold()
    if any(marker in text for marker in _IRRELEVANT):
        return "irrelevant_source", "employment or recruiting language"
    if any(marker in text for marker in _CONTEXTUAL):
        return "contextual_source", "market report or industry context"
    if any(marker in text for marker in _DISCOVERY):
        return "discovery_source", "directory or trade-data language"
    if any(marker in text for marker in _BUYER):
        return "potential_buyer_website", "commercial organization language"
    return "unknown_source", "no source pattern matched"


def extract_leads(title: str, snippet: str) -> list[str]:
    """Return company names that the text explicitly labels. Do not infer one."""
    found: list[str] = []
    for match in _LEAD.finditer(f"{title}\n{snippet}"):
        name = " ".join(match.group(1).split()).strip(" -")
        if name and name not in found:
            found.append(name[:80])
    return found


def normalize_query(text: str) -> str:
    """Compare queries after case and whitespace folding."""
    return " ".join(text.casefold().split())
