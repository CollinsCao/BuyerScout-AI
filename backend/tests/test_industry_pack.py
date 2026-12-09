"""Industry pack loading rejects malformed configuration."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.industry.loader import default_industry_pack_dir, load_industry_pack, load_industry_packs

EXPECTED_ROLES = {
    "importer": True,
    "distributor": True,
    "wholesaler": True,
    "retailer": True,
    "private_label_brand": True,
    "oem_odm_sourcing_buyer": True,
    "foodservice_equipment_dealer": True,
    "end_buyer": True,
    "competitor": False,
    "unknown": False,
}


def test_home_appliances_pack_loads_and_hashes_stably() -> None:
    directory = default_industry_pack_dir()
    first = load_industry_packs(directory)["home_appliances"]
    second = load_industry_pack(directory / "home_appliances.yaml")

    assert first.id == "home_appliances"
    assert first.version == 2
    assert first.content_hash == second.content_hash
    assert len(first.content_hash) == 64
    categories = {category.id for category in first.product_categories}
    assert categories == {
        "residential_dishwashers",
        "commercial_dishwashers",
        "refrigerators",
        "range_hoods",
        "water_filtration_equipment",
        "commercial_kitchen_equipment",
    }
    assert {role.id: role.buyer_compatible for role in first.roles} == EXPECTED_ROLES
    assert all(role.description for role in first.roles)
    retailer = next(role for role in first.roles if role.id == "retailer")
    competitor = next(role for role in first.roles if role.id == "competitor")
    assert "import" in retailer.description.lower()
    assert "manufacturer" in competitor.description.lower()
    assert first.scoring.weights.product_relevance == 25
    assert first.scoring.weights.buyer_role_compatibility == 20
    assert first.scoring.weights.geographic_relevance == 15
    assert first.scoring.weights.commercial_fit == 15
    assert first.scoring.weights.buying_signal_strength == 15
    assert first.scoring.weights.evidence_quality == 10
    assert first.scoring.qualification_threshold == 60
    assert first.evidence_requirements.missing_evidence_points == 0
    assert first.evidence_requirements.snippet_can_verify is False
    assert first.freshness_policy.id == "reverify_after_14_days"
    assert first.freshness_policy.expires is False
    assert {item.id for item in first.exclusions} >= {"job_board"}
    assert first.search.max_queries == 12


def test_pack_schema_rejects_missing_duplicate_and_unknown_fields(tmp_path: Path) -> None:
    valid = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    payload = valid.model_dump(mode="json")
    missing = dict(payload)
    del missing["roles"]
    duplicate = dict(payload)
    duplicate["roles"] = [payload["roles"][0], payload["roles"][0]]
    unknown = dict(payload)
    unknown["surprise"] = True

    for broken in (missing, duplicate, unknown):
        path = tmp_path / "broken.yaml"
        path.write_text(yaml.safe_dump(broken), encoding="utf-8")
        with pytest.raises(ValueError):
            load_industry_pack(path)


def test_pack_schema_rejects_a_non_mapping_document(tmp_path: Path) -> None:
    path = tmp_path / "list.yaml"
    path.write_text("- not-a-pack\n", encoding="utf-8")

    with pytest.raises(ValueError):
        load_industry_pack(path)


def test_generic_loader_does_not_require_the_home_appliances_id(tmp_path: Path) -> None:
    source = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    payload = source.model_dump(mode="json")
    payload["id"] = "other_industry"
    payload["display_name"] = "Other Industry"
    path = tmp_path / "other_industry.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    loaded = load_industry_pack(path)

    assert loaded.id == "other_industry"
