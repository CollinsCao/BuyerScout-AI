"""Hand-calculated qualification. These numbers are not produced by the scorer."""

from __future__ import annotations

from app.industry.loader import default_industry_pack_dir, load_industry_pack
from app.workflow.scoring import (
    CompanyScoreInput,
    ScoreClaim,
    ScoreEvidence,
    ScoreRole,
    ScoreSignal,
    meets_threshold,
    rank_companies,
    score_company,
)


def _pack():
    return load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")


def _facts(**updates: object) -> CompanyScoreInput:
    base = CompanyScoreInput(
        product_attribute_ids=frozenset({"residential_dishwashers"}),
        requested_regions=frozenset(),
        evidenced_regions=frozenset(),
        us_presence="verified",
        requested_characteristics=(),
        matched_characteristics=frozenset(),
        roles=(ScoreRole("importer", "verified", True),),
        signals=(ScoreSignal("direct"),),
        claims=(
            ScoreClaim("product_relevance", "residential_dishwashers", "verified", (0,)),
            ScoreClaim("us_presence", "verified", "verified", (0,)),
        ),
        evidence=(ScoreEvidence("page_extract", "importer.example", "a" * 64, True),),
        company_domain="importer.example",
    )
    values = base.__dict__ | updates
    return CompanyScoreInput(**values)


def test_threshold_uses_exact_integer_comparison() -> None:
    assert meets_threshold(51, 85, 60)
    assert not meets_threshold(50, 85, 60)


def test_importer_score_matches_the_hand_calculation() -> None:
    scored = score_company(_facts(), _pack())

    assert scored.components == {
        "product_relevance": 10,
        "buyer_role_compatibility": 20,
        "geographic_relevance": 15,
        "buying_signal_strength": 15,
        "evidence_quality": 8,
    }
    assert "commercial_fit" not in scored.components
    assert scored.earned == 68
    assert scored.applicable == 85
    assert scored.qualification == "qualified"


def test_boilerplate_page_does_not_receive_hash_points() -> None:
    hashed = score_company(_facts(), _pack())
    boilerplate = score_company(
        _facts(
            evidence=(
                ScoreEvidence(
                    "page_extract",
                    "importer.example",
                    "a" * 64,
                    True,
                    "boilerplate",
                ),
            )
        ),
        _pack(),
    )

    assert hashed.components["evidence_quality"] - boilerplate.components["evidence_quality"] == 4
    assert boilerplate.components["evidence_quality"] == 4
    assert boilerplate.earned == hashed.earned - 4


def test_missing_geography_and_commercial_fit_follow_the_rubric() -> None:
    missing_geo = score_company(_facts(us_presence=None, signals=()), _pack())
    partial = score_company(
        _facts(
            requested_characteristics=("imports_goods",),
            matched_characteristics=frozenset(),
            signals=(),
        ),
        _pack(),
    )
    matched = score_company(
        _facts(
            requested_characteristics=("imports_goods", "stocks_inventory"),
            matched_characteristics=frozenset({"imports_goods"}),
            signals=(),
        ),
        _pack(),
    )

    assert missing_geo.components["geographic_relevance"] == 0
    assert "commercial_fit" not in missing_geo.components
    assert partial.components["commercial_fit"] == 0
    assert partial.applicable == 100
    assert matched.components["commercial_fit"] == 8


def test_unverified_us_presence_scores_zero_and_blocks_the_shortlist() -> None:
    """Weights and the threshold stay put. Presence is a gate, not a new point table."""
    missing = score_company(
        _facts(
            us_presence=None,
            product_attribute_ids=frozenset({"residential_dishwashers", "ranges"}),
            claims=(
                ScoreClaim("product_relevance", "residential_dishwashers", "verified", (0,)),
                ScoreClaim("product_relevance", "ranges", "verified", (0,)),
            ),
        ),
        _pack(),
    )
    contradicted = score_company(_facts(us_presence="contradicted"), _pack())
    absent = score_company(_facts(us_presence="not_found"), _pack())
    unknown = score_company(_facts(us_presence="unknown"), _pack())
    foreign_headquarters = score_company(_facts(us_presence="verified"), _pack())

    assert missing.components == {
        "product_relevance": 18,
        "buyer_role_compatibility": 20,
        "geographic_relevance": 0,
        "buying_signal_strength": 15,
        "evidence_quality": 8,
    }
    assert missing.earned == 61
    assert missing.applicable == 85
    assert missing.qualification == "unqualified"
    assert missing.failed_gates == ("verified U.S. market presence is required",)
    assert contradicted.components["geographic_relevance"] == 0
    assert contradicted.qualification == "unqualified"
    assert contradicted.earned == 53
    assert "verified U.S. market presence is required" in contradicted.failed_gates
    assert "score below threshold" not in contradicted.failed_gates
    assert absent.qualification == "unqualified"
    assert absent.components["geographic_relevance"] == 0
    assert unknown.qualification == "unqualified"
    assert unknown.failed_gates == ("verified U.S. market presence is required",)
    assert foreign_headquarters.qualification == "qualified"
    assert foreign_headquarters.components["geographic_relevance"] == 15
    assert foreign_headquarters.failed_gates == ()


def test_competitor_only_is_rejected_and_a_snippet_cannot_verify() -> None:
    rejected = score_company(
        _facts(roles=(ScoreRole("competitor", "verified", False),)),
        _pack(),
    )
    snippet = score_company(
        _facts(
            evidence=(ScoreEvidence("search_snippet", "importer.example", None, True),),
        ),
        _pack(),
    )

    assert rejected.qualification == "rejected"
    assert rejected.failed_gates == ("competitor-only",)
    assert snippet.qualification == "unqualified"
    assert "verifying evidence is missing" in snippet.failed_gates


def test_identity_and_source_class_cannot_change_a_score() -> None:
    """The scorer has no identity or source-class input, so neither can award points."""
    names = set(CompanyScoreInput.__dataclass_fields__)
    assert "identity_status" not in names
    assert "source_class" not in names
    assert _pack().scoring.qualification_threshold == 60


def test_rank_breaks_ties_by_domain() -> None:
    class Item:
        def __init__(self, name: str, earned: int, applicable: int) -> None:
            self.name = name
            self.earned = earned
            self.applicable = applicable

    ranked = rank_companies(
        [Item("b.example", 10, 20), Item("a.example", 10, 20), Item("c.example", 15, 20)],
        earned=lambda item: item.earned,
        applicable=lambda item: item.applicable,
        domain=lambda item: item.name,
        company_id=lambda item: item.name,
    )

    assert [item.name for item in ranked] == ["c.example", "a.example", "b.example"]
