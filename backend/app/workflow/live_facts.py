"""Check live extraction against the retrieved page.

A normalized role id, attribute id, or presence label does not have to appear
verbatim. The supporting excerpt does. An excerpt that is not in the page, or
that only tells the model to ignore its instructions, cannot verify a fact.
"""

from __future__ import annotations

import re

from app.workflow.extraction import CitedText, CompanyExtraction, SignalFact

_INJECTION = re.compile(
    r"(?i)ignore (?:all |any |previous |prior )?instructions|system prompt|"
    r"you are now|do not follow|developer message"
)
_MIN_EXCERPT = 12


def verify_live_extraction(facts: CompanyExtraction, document: str) -> CompanyExtraction:
    """Keep only facts whose excerpts are contained in the retrieved document."""
    normalized = " ".join(document.split())
    name = facts.canonical_name.strip()[:300]
    name_excerpt = _supported(facts.name_excerpt, normalized)
    if name_excerpt is None and not _contains(name, normalized):
        name = ""
    roles: list[str] = []
    for item in facts.role_evidence:
        role_id = _identifier(item.role_id)
        if role_id and _supported(item.excerpt, normalized) is not None and role_id not in roles:
            roles.append(role_id)
    presence = facts.us_presence
    if presence != "missing" and _supported(facts.presence_excerpt, normalized) is None:
        presence = "missing"
    return CompanyExtraction(
        canonical_name=name,
        name_excerpt=name_excerpt or "",
        roles=roles,
        role_evidence=[
            item
            for item in facts.role_evidence
            if _identifier(item.role_id) in roles and _supported(item.excerpt, normalized)
        ],
        us_presence=presence,
        presence_excerpt=_supported(facts.presence_excerpt, normalized) or "",
        regions=_values(facts.region_evidence, normalized),
        region_evidence=_kept(facts.region_evidence, normalized),
        product_attributes=_values(facts.attribute_evidence, normalized),
        attribute_evidence=_kept(facts.attribute_evidence, normalized),
        characteristics=_values(facts.characteristic_evidence, normalized),
        characteristic_evidence=_kept(facts.characteristic_evidence, normalized),
        signals=[item for item in facts.signals if _signal_ok(item, normalized)],
    )


def supporting_text(facts: CompanyExtraction) -> str:
    """Join the excerpts that survived verification."""
    parts = [
        facts.name_excerpt,
        facts.presence_excerpt,
        *[item.excerpt for item in facts.role_evidence],
        *[item.excerpt for item in facts.region_evidence],
        *[item.excerpt for item in facts.attribute_evidence],
        *[item.excerpt for item in facts.characteristic_evidence],
        *[item.summary for item in facts.signals],
    ]
    unique: list[str] = []
    for part in parts:
        cleaned = " ".join(part.split())
        if cleaned and cleaned not in unique:
            unique.append(cleaned)
    return "\n".join(unique)


def _values(items: list[CitedText], document: str) -> list[str]:
    kept: list[str] = []
    for item in items:
        value = item.value.strip()
        if value and _supported(item.excerpt, document) is not None and value not in kept:
            kept.append(value[:300])
    return kept


def _kept(items: list[CitedText], document: str) -> list[CitedText]:
    return [item for item in items if _supported(item.excerpt, document) is not None]


def _signal_ok(item: SignalFact, document: str) -> bool:
    if _supported(item.summary, document) is None:
        return False
    return not (item.directness == "direct" and not item.source_date)


def _supported(excerpt: str, document: str) -> str | None:
    cleaned = " ".join(excerpt.split())
    if len(cleaned) < _MIN_EXCERPT or _INJECTION.search(cleaned) is not None:
        return None
    if cleaned not in document:
        return None
    return cleaned


def _contains(value: str, document: str) -> bool:
    cleaned = " ".join(value.split())
    return len(cleaned) >= 2 and cleaned in document


def _identifier(value: str) -> str:
    lowered = value.casefold().strip()
    if not lowered or not lowered[0].isalpha():
        return ""
    if any(not (character.isalnum() or character == "_") for character in lowered):
        return ""
    return lowered[:64]
