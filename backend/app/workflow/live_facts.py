"""Check live extraction against the retrieved page.

A normalized role id, attribute id, or presence label does not have to appear
verbatim. The supporting excerpt does. Containment is required and is not
treated as proof: a negated sentence, a sentence about a different company, an
ambiguous role word, or a prompt-injection sentence does not verify a fact.
Conflicts across pages stay contradicted or unknown. A newer retrieval date
does not overturn that. This module does not call a model.
"""

from __future__ import annotations

import re
from datetime import datetime

from app.workflow.extraction import CitedText, CompanyExtraction, Presence, SignalFact

_INJECTION = re.compile(
    r"(?i)ignore (?:all |any |previous |prior )?instructions|system prompt|"
    r"you are now|do not follow|developer message"
)
_NEGATION = re.compile(
    r"\b(?:not|no|never|without|cannot|can't|don't|doesn't|isn't|aren't|"
    r"wasn't|weren't|no longer|former|previously|outside)\b",
    re.IGNORECASE,
)
_CLOSED = re.compile(
    r"\b(?:closed|expired|awarded|archived|past due|no longer accepting|"
    r"deadline has passed)\b",
    re.IGNORECASE,
)
_US = re.compile(r"\b(?:united states|u\.s\.a\.|u\.s\.|usa)\b", re.IGNORECASE)
_US_ACTIVITY = re.compile(
    r"\b(?:sell|sells|selling|ship|ships|shipping|import|imports|distribute|"
    r"distributes|warehouse|office|operations|customers|presence|located|"
    r"headquartered|operates|operate)\b",
    re.IGNORECASE,
)
_FIRST_PERSON = re.compile(r"\b(?:we|our|us)\b", re.IGNORECASE)
_PROPER = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b")
_MIN_EXCERPT = 12
_ROLE_CUES: dict[str, tuple[str, ...]] = {
    "importer": ("importer", "importers", "import", "imports", "importing"),
    "distributor": (
        "distributor",
        "distributors",
        "distribute",
        "distributes",
        "distribution",
    ),
    "wholesaler": ("wholesaler", "wholesalers", "wholesale"),
    "retailer": ("retailer", "retailers"),
    "private_label_brand": ("private-label", "private label"),
    "oem_odm_sourcing_buyer": ("oem", "odm"),
    "foodservice_equipment_dealer": ("foodservice", "food service"),
    "end_buyer": ("end buyer", "end-buyer"),
    "competitor": ("competitor", "competitors"),
}
_NAME_STOP = frozenset(
    {
        "appliance",
        "appliances",
        "company",
        "companies",
        "corporation",
        "group",
        "import",
        "imports",
        "importer",
        "importers",
        "distributor",
        "distributors",
        "supply",
        "trading",
    }
)
_GEO_PHRASES = frozenset(
    {
        "united states",
        "united kingdom",
        "new york",
        "north america",
        "south america",
        "los angeles",
        "san francisco",
    }
)


def verify_live_extraction(facts: CompanyExtraction, document: str) -> CompanyExtraction:
    """Keep a fact only when the page supports it and does not contradict it."""
    normalized = " ".join(document.split())
    name = facts.canonical_name.strip()[:300]
    name_excerpt = _supported(facts.name_excerpt, normalized)
    if name_excerpt is None and not _contains(name, normalized):
        name = ""
    roles: list[str] = []
    for item in facts.role_evidence:
        role_id = _identifier(item.role_id)
        excerpt = _supported(item.excerpt, normalized)
        if role_id and excerpt is not None and _role_supported(role_id, excerpt, normalized, name):
            if role_id not in roles:
                roles.append(role_id)
    presence, presence_excerpt = _presence(facts, normalized, name)
    signals = [_signal(item, normalized, name) for item in facts.signals]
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
        presence_excerpt=presence_excerpt,
        regions=_values(facts.region_evidence, normalized),
        region_evidence=_kept(facts.region_evidence, normalized),
        product_attributes=_values(facts.attribute_evidence, normalized),
        attribute_evidence=_kept(facts.attribute_evidence, normalized),
        characteristics=_values(facts.characteristic_evidence, normalized),
        characteristic_evidence=_kept(facts.characteristic_evidence, normalized),
        signals=[item for item in signals if item is not None],
    )


def apply_cross_page_conflicts(
    merged: CompanyExtraction,
    pages: list[tuple[datetime, str]],
    company_name: str,
) -> CompanyExtraction:
    """Drop a role or presence claim that any page contradicts.

    Pages are ordered by retrieval time only so the caller can pass the dates.
    The newer page does not win.
    """
    blocked: set[str] = set()
    presence = merged.us_presence
    ordered = [document for _retrieved_at, document in sorted(pages, key=lambda item: item[0])]
    for document in ordered:
        normalized = " ".join(document.split())
        blocked.update(contradicted_roles(normalized, company_name))
        if _presence_from_document(normalized, company_name) == "contradicted":
            presence = "contradicted"
    roles = [role for role in merged.roles if role not in blocked]
    return merged.model_copy(update={"roles": roles, "us_presence": presence})


def contradicted_roles(document: str, company_name: str) -> frozenset[str]:
    """Role ids the page explicitly negates for this company."""
    found: set[str] = set()
    for sentence in _sentences(document):
        if not _about_company(sentence, company_name) or _tainted(sentence):
            continue
        for role_id, cues in _ROLE_CUES.items():
            if _cue_outside_name(sentence, cues, company_name) and _cue_is_negated(
                sentence, cues
            ):
                found.add(role_id)
    return frozenset(found)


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


def _presence(
    facts: CompanyExtraction,
    document: str,
    name: str,
) -> tuple[Presence, str]:
    excerpt = _supported(facts.presence_excerpt, document)
    sentence = _sentence_containing(document, excerpt) if excerpt else ""
    assessment = _presence_from_document(document, name) if name else "missing"
    if assessment == "contradicted":
        denial = _denial_sentence(document, name)
        return "contradicted", denial or excerpt or ""
    if (
        facts.us_presence == "verified"
        and excerpt
        and name
        and not _tainted(sentence)
        and _about_company(sentence, name)
        and _us_affirmed(sentence, name)
    ):
        return "verified", excerpt
    if facts.us_presence == "contradicted" and excerpt and not _tainted(sentence):
        return "contradicted", excerpt
    return "missing", ""


def _presence_from_document(document: str, company_name: str) -> str:
    affirmed = False
    denied = False
    for sentence in _sentences(document):
        if not _about_company(sentence, company_name) or _tainted(sentence):
            continue
        if not _US.search(sentence):
            continue
        if _us_denied(sentence):
            denied = True
        elif _us_affirmed(sentence, company_name):
            affirmed = True
    if denied:
        return "contradicted"
    if affirmed:
        return "verified"
    return "missing"


def _role_supported(role_id: str, excerpt: str, document: str, name: str) -> bool:
    cues = _ROLE_CUES.get(role_id)
    if cues is None or not name:
        return False
    sentence = _sentence_containing(document, excerpt)
    if _tainted(sentence) or _tainted(excerpt):
        return False
    if not _cue_outside_name(excerpt, cues, name):
        return False
    if _cue_is_negated(sentence, cues):
        return False
    return _about_company(sentence, name)


def _signal(item: SignalFact, document: str, name: str) -> SignalFact | None:
    summary = _supported(item.summary, document)
    if summary is None:
        return None
    sentence = _sentence_containing(document, summary)
    if _tainted(sentence):
        return None
    if name and _names_someone_else(sentence, name) and not _about_company(sentence, name):
        return None
    directness = item.directness
    if _CLOSED.search(sentence):
        if not item.source_date:
            return None
        directness = "indirect"
    elif directness == "direct" and not item.source_date:
        return None
    if directness == item.directness:
        return item.model_copy(update={"summary": summary})
    return item.model_copy(update={"summary": summary, "directness": directness})


def _values(items: list[CitedText], document: str) -> list[str]:
    kept: list[str] = []
    for item in items:
        value = item.value.strip()
        excerpt = _supported(item.excerpt, document)
        if not value or excerpt is None or _tainted(_sentence_containing(document, excerpt)):
            continue
        if value not in kept:
            kept.append(value[:300])
    return kept


def _kept(items: list[CitedText], document: str) -> list[CitedText]:
    return [
        item
        for item in items
        if _supported(item.excerpt, document) is not None
        and not _tainted(_sentence_containing(document, " ".join(item.excerpt.split())))
    ]


def _denial_sentence(document: str, company_name: str) -> str:
    for sentence in _sentences(document):
        if (
            _about_company(sentence, company_name)
            and not _tainted(sentence)
            and _US.search(sentence)
            and _us_denied(sentence)
            and len(sentence) >= _MIN_EXCERPT
        ):
            return sentence[:500]
    return ""


def _sentences(document: str) -> list[str]:
    normalized = " ".join(document.split())
    parts = re.split(r"(?<=[.!?])\s+", normalized)
    return [part.strip() for part in parts if part.strip()]


def _sentence_containing(document: str, excerpt: str) -> str:
    index = document.find(excerpt)
    if index < 0:
        return excerpt
    previous = max(
        document.rfind(".", 0, index),
        document.rfind("!", 0, index),
        document.rfind("?", 0, index),
    )
    endings = [
        position
        for mark in ".!?"
        if (position := document.find(mark, index + len(excerpt))) >= 0
    ]
    end = min(endings) if endings else len(document)
    return document[previous + 1 : end].strip()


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


def _tainted(text: str) -> bool:
    return _INJECTION.search(text) is not None


def _has_cue(text: str, cues: tuple[str, ...]) -> bool:
    lowered = text.casefold()
    return any(_cue_at(lowered, cue) is not None for cue in cues)


def _cue_is_negated(sentence: str, cues: tuple[str, ...]) -> bool:
    lowered = sentence.casefold()
    for cue in cues:
        index = _cue_at(lowered, cue)
        if index is not None and _NEGATION.search(lowered[:index]):
            return True
    return False


def _cue_at(text: str, cue: str) -> int | None:
    match = re.search(rf"(?<![a-z0-9]){re.escape(cue)}(?![a-z0-9])", text)
    if match is None:
        return None
    return match.start()


def _us_denied(sentence: str) -> bool:
    match = _US.search(sentence)
    if match is None:
        return False
    return _NEGATION.search(sentence[: match.start()]) is not None


def _us_affirmed(sentence: str, name: str) -> bool:
    return (
        _US.search(sentence) is not None
        and _US_ACTIVITY.search(_without_name(sentence, name)) is not None
        and not _us_denied(sentence)
    )


def _cue_outside_name(text: str, cues: tuple[str, ...], name: str) -> bool:
    """A role or activity word inside the company name is not evidence."""
    return _has_cue(_without_name(text, name), cues)


def _without_name(text: str, name: str) -> str:
    cleaned = " ".join(name.split())
    if len(cleaned) < 2:
        return text
    return re.sub(re.escape(cleaned), " ", text, flags=re.IGNORECASE)


def _about_company(sentence: str, name: str) -> bool:
    cleaned = " ".join(name.split())
    if len(cleaned) < 2:
        return False
    lowered = sentence.casefold()
    if cleaned.casefold() in lowered:
        return True
    tokens = [
        token.casefold()
        for token in re.findall(r"[A-Za-z0-9]+", cleaned)
        if len(token) >= 5 and token.casefold() not in _NAME_STOP
    ]
    if tokens and any(token in lowered for token in tokens):
        return True
    return _FIRST_PERSON.search(sentence) is not None and not _names_someone_else(sentence, cleaned)


def _names_someone_else(sentence: str, name: str) -> bool:
    name_cf = name.casefold()
    for match in _PROPER.finditer(sentence):
        phrase = match.group(0).casefold()
        if phrase in name_cf or phrase in _GEO_PHRASES:
            continue
        return True
    return False


def _identifier(value: str) -> str:
    lowered = value.casefold().strip()
    if not lowered or not lowered[0].isalpha():
        return ""
    if any(not (character.isalnum() or character == "_") for character in lowered):
        return ""
    return lowered[:64]
