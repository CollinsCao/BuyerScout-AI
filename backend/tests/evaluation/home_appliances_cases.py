"""Manually authored offline cases. These are fixtures, not live model labels."""

from __future__ import annotations

from typing import TypedDict


class EvaluationCase(TypedDict):
    case_id: str
    description: str
    regions: list[str]
    buyer_categories: list[str]
    category_id: str | None
    uncertainties: bool
    buyer_query_label: str | None
    competitor_query: bool
    absent_roles: list[str]
    forbidden_text: list[str]


CASES: list[EvaluationCase] = [
    {
        "case_id": "residential_dishwasher_importer_ca",
        "description": "Residential dishwashers for export to importers in California.",
        "regions": ["CA"],
        "buyer_categories": ["importer"],
        "category_id": "residential_dishwashers",
        "uncertainties": True,
        "buyer_query_label": "Importer",
        "competitor_query": False,
        "absent_roles": ["retailer", "competitor"],
        "forbidden_text": ["240V", "parking"],
    },
    {
        "case_id": "commercial_dishwasher_dealer_tx",
        "description": (
            "Commercial dishwashers for foodservice equipment dealers in Texas restaurants."
        ),
        "regions": ["TX"],
        "buyer_categories": ["foodservice_equipment_dealer"],
        "category_id": "commercial_dishwashers",
        "uncertainties": True,
        "buyer_query_label": "Foodservice equipment dealer",
        "competitor_query": False,
        "absent_roles": ["importer"],
        "forbidden_text": ["license plate"],
    },
    {
        "case_id": "refrigerator_retailer_national",
        "description": (
            "Refrigerators offered to United States retailers. Retail sale is not an import claim."
        ),
        "regions": [],
        "buyer_categories": ["retailer"],
        "category_id": "refrigerators",
        "uncertainties": True,
        "buyer_query_label": "Retailer",
        "competitor_query": False,
        "absent_roles": ["importer", "competitor"],
        "forbidden_text": ["480V"],
    },
    {
        "case_id": "range_hood_wholesaler_ny",
        "description": "Range hoods for wholesalers serving New York appliance showrooms.",
        "regions": ["NY"],
        "buyer_categories": ["wholesaler"],
        "category_id": "range_hoods",
        "uncertainties": True,
        "buyer_query_label": "Wholesaler",
        "competitor_query": False,
        "absent_roles": ["end_buyer"],
        "forbidden_text": [],
    },
    {
        "case_id": "water_filtration_end_buyer_fl",
        "description": "Water filtration equipment for an end buyer operating Florida facilities.",
        "regions": ["FL"],
        "buyer_categories": ["end_buyer"],
        "category_id": "water_filtration_equipment",
        "uncertainties": True,
        "buyer_query_label": "End buyer",
        "competitor_query": False,
        "absent_roles": ["distributor"],
        "forbidden_text": [],
    },
    {
        "case_id": "commercial_kitchen_oem_il",
        "description": "Commercial kitchen equipment for an OEM/ODM sourcing buyer in Illinois.",
        "regions": ["IL"],
        "buyer_categories": ["oem_odm_sourcing_buyer"],
        "category_id": "commercial_kitchen_equipment",
        "uncertainties": True,
        "buyer_query_label": "OEM/ODM sourcing buyer",
        "competitor_query": False,
        "absent_roles": ["retailer"],
        "forbidden_text": [],
    },
    {
        "case_id": "private_label_residential_ambiguous_spec",
        "description": (
            "Private-label residential dishwashers. "
            "Width, energy use, and capacity were not stated."
        ),
        "regions": ["NJ"],
        "buyer_categories": ["private_label_brand"],
        "category_id": "residential_dishwashers",
        "uncertainties": True,
        "buyer_query_label": "Private-label brand",
        "competitor_query": False,
        "absent_roles": ["importer"],
        "forbidden_text": ["kWh", "decibel"],
    },
    {
        "case_id": "ambiguous_kitchen_equipment",
        "description": (
            "Equipment wanted by distributors for kitchens. The product family was not named."
        ),
        "regions": ["OH"],
        "buyer_categories": ["distributor"],
        "category_id": None,
        "uncertainties": True,
        "buyer_query_label": "Distributor",
        "competitor_query": False,
        "absent_roles": ["end_buyer"],
        "forbidden_text": ["residential_dishwashers"],
    },
    {
        "case_id": "negative_recruiting_language",
        "description": (
            "Commercial dishwashers for distributors. "
            "Do not use recruiting, careers, or job listings."
        ),
        "regions": ["GA"],
        "buyer_categories": ["distributor"],
        "category_id": "commercial_dishwashers",
        "uncertainties": True,
        "buyer_query_label": "Distributor",
        "competitor_query": False,
        "absent_roles": ["unknown"],
        "forbidden_text": ["careers"],
    },
    {
        "case_id": "competitor_and_wholesaler",
        "description": (
            "Range hoods for wholesalers, plus a separate look at competing manufacturers."
        ),
        "regions": ["WA"],
        "buyer_categories": ["wholesaler", "competitor"],
        "category_id": "range_hoods",
        "uncertainties": True,
        "buyer_query_label": "Wholesaler",
        "competitor_query": True,
        "absent_roles": ["importer"],
        "forbidden_text": [],
    },
    {
        "case_id": "multi_role_importer_and_distributor",
        "description": "Water filtration equipment for both importers and distributors in Arizona.",
        "regions": ["AZ"],
        "buyer_categories": ["importer", "distributor"],
        "category_id": "water_filtration_equipment",
        "uncertainties": True,
        "buyer_query_label": "Importer",
        "competitor_query": False,
        "absent_roles": ["competitor"],
        "forbidden_text": [],
    },
    {
        "case_id": "missing_buyer_preference_stays_pack_bounded",
        "description": (
            "Refrigerators for the United States. "
            "No buyer type or technical specification was provided."
        ),
        "regions": [],
        "buyer_categories": [],
        "category_id": "refrigerators",
        "uncertainties": True,
        "buyer_query_label": "Distributor",
        "competitor_query": False,
        "absent_roles": ["competitor", "unknown"],
        "forbidden_text": ["240V"],
    },
]
