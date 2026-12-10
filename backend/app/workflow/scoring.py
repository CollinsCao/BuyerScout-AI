"""Deterministic qualification. Point caps come from the industry pack."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from app.domain.contracts import IndustryPack

Qualification = Literal["qualified", "unqualified", "rejected"]
US_PRESENCE_GATE = "verified U.S. market presence is required"
_PRODUCT_BASE = 25
_ROLE_BASE = 20
_GEO_BASE = 15
_SIGNAL_BASE = 15
_EVIDENCE_BASE = 10
_MATERIAL_CLAIMS = frozenset(
    {
        "product_relevance",
        "us_presence",
        "geographic_coverage",
        "business_description",
        "product_or_service",
    }
)


@dataclass(frozen=True)
class ScoreEvidence:
    """One evidence row the scorer can see. Page text is not included."""

    source_type: str
    registrable_domain: str
    content_hash: str | None
    retrieved_at_present: bool
    content_quality: str = "substantive"


@dataclass(frozen=True)
class ScoreClaim:
    """A claim and the evidence indexes it cites."""

    claim_type: str
    value: str
    status: str
    evidence_indexes: tuple[int, ...]


@dataclass(frozen=True)
class ScoreRole:
    """A role already checked against the loaded pack."""

    role_id: str
    status: str
    buyer_compatible: bool


@dataclass(frozen=True)
class ScoreSignal:
    """The directness group used for the signal cap."""

    directness: str


@dataclass(frozen=True)
class CompanyScoreInput:
    """Facts the ranking function is allowed to use."""

    product_attribute_ids: frozenset[str]
    requested_regions: frozenset[str]
    evidenced_regions: frozenset[str]
    us_presence: str | None
    requested_characteristics: tuple[str, ...]
    matched_characteristics: frozenset[str]
    roles: tuple[ScoreRole, ...]
    signals: tuple[ScoreSignal, ...]
    claims: tuple[ScoreClaim, ...]
    evidence: tuple[ScoreEvidence, ...]
    company_domain: str | None


@dataclass(frozen=True)
class CompanyScore:
    """Integer points and the unrounded qualification decision."""

    qualification: Qualification
    earned: int
    applicable: int
    components: dict[str, int]
    failed_gates: tuple[str, ...]

    @property
    def explanation(self) -> str:
        parts = [f"{name}={points}" for name, points in self.components.items()]
        parts.append(f"earned={self.earned}")
        parts.append(f"applicable={self.applicable}")
        if self.failed_gates:
            parts.append("failed=" + ", ".join(self.failed_gates))
        else:
            parts.append("gates=passed")
        return "; ".join(parts)


def meets_threshold(earned: int, applicable: int, threshold: int) -> bool:
    """Compare the unrounded ratio with the pack threshold using integers."""
    if applicable <= 0:
        return False
    return earned * 100 >= threshold * applicable


def score_company(facts: CompanyScoreInput, pack: IndustryPack) -> CompanyScore:
    """Score one company from pack weights. Missing evidence contributes zero."""
    weights = pack.scoring.weights
    product = _product_points(facts, weights.product_relevance)
    role = _role_points(facts, weights.buyer_role_compatibility)
    geography = _geography_points(facts, weights.geographic_relevance)
    commercial = _commercial_points(facts, weights.commercial_fit)
    signal = _signal_points(facts, weights.buying_signal_strength)
    evidence = _evidence_points(facts, weights.evidence_quality)
    components = {
        "product_relevance": product,
        "buyer_role_compatibility": role,
        "geographic_relevance": geography,
        "buying_signal_strength": signal,
        "evidence_quality": evidence,
    }
    applicable = (
        weights.product_relevance
        + weights.buyer_role_compatibility
        + weights.geographic_relevance
        + weights.buying_signal_strength
        + weights.evidence_quality
    )
    if commercial is not None:
        components["commercial_fit"] = commercial
        applicable += weights.commercial_fit
    earned = sum(components.values())
    failed: list[str] = []
    verified_buyer = any(
        role_item.status == "verified" and role_item.buyer_compatible for role_item in facts.roles
    )
    verified_competitor = any(
        role_item.role_id == "competitor" and role_item.status == "verified"
        for role_item in facts.roles
    )
    if not meets_threshold(earned, applicable, pack.scoring.qualification_threshold):
        failed.append("score below threshold")
    if product <= 0:
        failed.append("verified product relevance is missing")
    if not verified_buyer:
        failed.append("verified buyer role is missing")
    if not _has_verifying_evidence(facts):
        failed.append("verifying evidence is missing")
    if facts.us_presence != "verified":
        failed.append(US_PRESENCE_GATE)
    if verified_competitor and not verified_buyer:
        return CompanyScore("rejected", earned, applicable, components, ("competitor-only",))
    if failed:
        return CompanyScore("unqualified", earned, applicable, components, tuple(failed))
    return CompanyScore("qualified", earned, applicable, components, ())


def rank_companies[T](
    items: list[T],
    *,
    earned: Callable[[T], int],
    applicable: Callable[[T], int],
    domain: Callable[[T], str | None],
    company_id: Callable[[T], str],
) -> list[T]:
    """Sort by the unrounded ratio, then domain, then the stable company id."""

    def key(item: T) -> tuple[Fraction, str, str]:
        applicable_points = applicable(item)
        ratio = Fraction(earned(item), applicable_points) if applicable_points else Fraction(0)
        return (-ratio, domain(item) or "", company_id(item))

    return sorted(items, key=key)


def _product_points(facts: CompanyScoreInput, maximum: int) -> int:
    matched = {
        claim.value
        for claim in facts.claims
        if claim.claim_type == "product_relevance"
        and claim.status == "verified"
        and claim.value in facts.product_attribute_ids
    }
    overlap = len(matched)
    if overlap <= 0:
        return 0
    if overlap == 1:
        return _scale(10, _PRODUCT_BASE, maximum)
    if overlap == 2:
        return _scale(18, _PRODUCT_BASE, maximum)
    return maximum


def _role_points(facts: CompanyScoreInput, maximum: int) -> int:
    verified_buyer = any(
        item.status == "verified" and item.buyer_compatible for item in facts.roles
    )
    verified_competitor = any(
        item.role_id == "competitor" and item.status == "verified" for item in facts.roles
    )
    inferred_buyer = any(
        item.status == "inferred" and item.buyer_compatible for item in facts.roles
    )
    if verified_buyer and not verified_competitor:
        return _scale(20, _ROLE_BASE, maximum)
    if verified_buyer and verified_competitor:
        return _scale(10, _ROLE_BASE, maximum)
    if inferred_buyer and not verified_competitor:
        return _scale(8, _ROLE_BASE, maximum)
    return 0


def _geography_points(facts: CompanyScoreInput, maximum: int) -> int:
    if facts.us_presence != "verified":
        return 0
    if not facts.requested_regions or facts.requested_regions <= facts.evidenced_regions:
        return _scale(15, _GEO_BASE, maximum)
    return _scale(10, _GEO_BASE, maximum)


def _commercial_points(facts: CompanyScoreInput, maximum: int) -> int | None:
    requested = len(facts.requested_characteristics)
    if requested == 0:
        return None
    matched = sum(
        1
        for item in facts.requested_characteristics
        if item in facts.matched_characteristics
    )
    numerator = maximum * matched
    quotient, remainder = divmod(numerator, requested)
    if remainder * 2 >= requested:
        quotient += 1
    return min(quotient, maximum)


def _signal_points(facts: CompanyScoreInput, maximum: int) -> int:
    groups = {item.directness for item in facts.signals}
    if "direct" in groups:
        return _scale(15, _SIGNAL_BASE, maximum)
    if "indirect" in groups:
        return _scale(8, _SIGNAL_BASE, maximum)
    if "inferred" in groups:
        return _scale(3, _SIGNAL_BASE, maximum)
    return 0


def _evidence_points(facts: CompanyScoreInput, maximum: int) -> int:
    points = 0
    if any(
        item.source_type == "page_extract"
        and item.content_hash
        and item.registrable_domain == facts.company_domain
        and item.content_quality == "substantive"
        for item in facts.evidence
    ):
        points += _scale(4, _EVIDENCE_BASE, maximum)
    verified = [claim for claim in facts.claims if claim.status == "verified"]
    material = [claim for claim in verified if claim.claim_type in _MATERIAL_CLAIMS]
    if len(material) >= 2:
        points += _scale(3, _EVIDENCE_BASE, maximum)
    domains = {
        facts.evidence[index].registrable_domain
        for claim in verified
        for index in claim.evidence_indexes
        if index < len(facts.evidence)
        and facts.evidence[index].source_type in {"page_extract", "procurement_notice"}
    }
    if len(domains) >= 2:
        points += _scale(2, _EVIDENCE_BASE, maximum)
    cited = [
        facts.evidence[index]
        for claim in facts.claims
        for index in claim.evidence_indexes
        if index < len(facts.evidence)
    ]
    if cited and all(item.retrieved_at_present for item in cited):
        points += _scale(1, _EVIDENCE_BASE, maximum)
    return min(points, maximum)


def _has_verifying_evidence(facts: CompanyScoreInput) -> bool:
    for claim in facts.claims:
        if claim.status != "verified":
            continue
        for index in claim.evidence_indexes:
            if index >= len(facts.evidence):
                continue
            if facts.evidence[index].source_type in {"page_extract", "procurement_notice"}:
                return True
    return False


def _scale(points: int, base: int, maximum: int) -> int:
    if base <= 0:
        return 0
    return (points * maximum) // base
