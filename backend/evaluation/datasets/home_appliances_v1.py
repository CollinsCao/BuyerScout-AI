"""home_appliances_v1.

Gold labels in this module were written from each case narrative and the page
text. They were not copied from a research run. The runner must pass only
research_input and provider_responses into discovery.

The held-out domain unretrieved-buyer.example is a relevant buyer that the
offline provider responses never return.
"""

from __future__ import annotations

HASH = "abdd1721639011e95f07e00c34f80030b9eae53e26a247a3a75a7ecf7a83096a"
DATASET_ID = "home_appliances_v1"
VERSION = 1
PACK_ID = "home_appliances"
MARKER = "GOLD_LABEL_NOT_FOR_DISCOVERY"
DESCRIPTION = (
    "Residential dishwashers for sale to United States importers, distributors, and wholesalers."
)
NOTE = f"Hand-authored judgment. {MARKER}"

_BUYERS = ["importer", "distributor", "wholesaler", "retailer"]


def _hit(url: str, title: str, snippet: str, rank: int) -> dict[str, object]:
    return {"url": url, "title": title, "snippet": snippet, "rank": rank}


def _page(
    name: str,
    roles: list[str],
    presence: list[str],
    prose: str,
    signals: list[str] | None = None,
) -> str:
    lines = [f"company-name: {name}"]
    lines.extend(f"buyer-role: {role}" for role in roles)
    lines.extend(f"us-presence: {item}" for item in presence)
    lines.append("product-attribute: residential_dishwashers")
    lines.append(prose)
    if signals:
        lines.extend(signals)
    return "\n".join(lines) + "\n"


def _supported(domain: str, presence_value: str = "verified") -> list[dict[str, object]]:
    return [
        {
            "domain": domain,
            "claim_type": "us_presence",
            "value": presence_value,
            "supported": True,
        },
        {
            "domain": domain,
            "claim_type": "product_relevance",
            "value": "residential_dishwashers",
            "supported": True,
        },
    ]


def _buyer(
    domain: str,
    relevant: bool,
    *,
    headquarters_country: str | None = None,
    note: str = "",
) -> dict[str, object]:
    row: dict[str, object] = {"domain": domain, "relevant_buyer": relevant, "note": note}
    if headquarters_country is not None:
        row["headquarters_country"] = headquarters_country
    return row


def _roles(domain: str, roles: list[str]) -> dict[str, object]:
    return {"domain": domain, "roles": roles}


def _case(
    case_id: str,
    coverage: list[str],
    batches: list[list[dict[str, object]]],
    pages: dict[str, str],
    buyers: list[dict[str, object]],
    roles: list[dict[str, object]] | None,
    claims: list[dict[str, object]] | None,
    signals: list[dict[str, object]] | None,
    clusters: list[dict[str, object]] | None = None,
    *,
    budget: dict[str, int] | None = None,
    expire_after_fetches: int | None = None,
    buyer_categories: list[str] | None = None,
) -> dict[str, object]:
    research: dict[str, object] = {
        "product_description": DESCRIPTION,
        "regions": [],
        "buyer_categories": buyer_categories or _BUYERS,
        "budget": budget or {},
    }
    if expire_after_fetches is not None:
        research["expire_after_fetches"] = expire_after_fetches
    return {
        "case_id": case_id,
        "dataset_id": DATASET_ID,
        "version": VERSION,
        "industry_pack_id": PACK_ID,
        "industry_pack_hash": HASH,
        "coverage": coverage,
        "research_input": research,
        "provider_responses": {"search_batches": batches, "pages": pages},
        "gold": {
            "buyers": buyers,
            "roles": roles,
            "duplicate_clusters": clusters,
            "claim_judgments": claims,
            "buying_signals": signals,
            "provenance_note": NOTE,
        },
    }


def _official(name: str) -> str:
    return f"{name} official website"


def _catalog(name: str) -> str:
    return f"{name} publishes a wholesale catalog of residential dishwashers."


CEDAR = "cedar-imports.example"
PINE = "pine-supply.example"
OAK = "oak-wholesale.example"
MAPLE = "maple-retail.example"
ELM = "elm-foodservice.example"
BIRCH = "birch-private.example"
ASH = "ash-oem.example"
DOGWOOD = "dogwood-end.example"
FIR = "fir-dual.example"
SPRUCE = "spruce-group.example"
OVERSEAS = "overseas-trading.example"
CONTRADICTED = "contradicted-supply.example"
SUMMIT = "summit-manufacturing.example"
RHEINWERK = "rheinwerk.example"
HARBOR = "harbor-imports.example"
HARBOR_TRADING = "harbor-trading.example"
QUARTZ = "quartz-template.example"
SNIPPET = "snippet-catalog.example"
SCORED = "scored-willow.example"
DEFERRED = "deferred-willow.example"
WEEKLY = "appliance-weekly.example"
TRADE = "trade-lists.example"
HELD_OUT = "unretrieved-buyer.example"

_CEDAR_SIGNAL = (
    "buying-signal: direct|2026-03-01|procurement_opportunity|"
    "Open solicitation for residential dishwashers"
)
_PINE_SIGNAL = (
    "buying-signal: indirect|2026-02-02|new_facility|"
    "Warehouse expansion for appliance distribution"
)
_OAK_SIGNAL = (
    "buying-signal: inferred||technology_upgrade|"
    "Possible equipment upgrade mentioned in passing"
)
_MAPLE_SIGNAL = (
    "buying-signal: direct|2026-01-15|request_for_proposal|"
    "Sample request language only"
)

_QUALIFYING = [
    (CEDAR, "Cedar Appliance Imports", ["importer"], [_CEDAR_SIGNAL]),
    (PINE, "Pine Supply Distribution", ["distributor"], [_PINE_SIGNAL]),
    (OAK, "Oak Wholesale Appliances", ["wholesaler"], [_OAK_SIGNAL]),
    (MAPLE, "Maple Retail Kitchens", ["retailer"], [_MAPLE_SIGNAL]),
    (ELM, "Elm Foodservice Equipment", ["foodservice_equipment_dealer"], None),
    (BIRCH, "Birch Private Label", ["private_label_brand"], None),
    (ASH, "Ash OEM Sourcing", ["oem_odm_sourcing_buyer"], None),
    (DOGWOOD, "Dogwood Facilities Group", ["end_buyer"], None),
    (FIR, "Fir Dualpath Imports", ["importer", "distributor"], None),
    (SPRUCE, "Spruce Group Wholesale", ["wholesaler"], None),
]


def _qualifying_case() -> dict[str, object]:
    pages: dict[str, str] = {}
    hits: list[dict[str, object]] = []
    buyers: list[dict[str, object]] = []
    roles: list[dict[str, object]] = []
    claims: list[dict[str, object]] = []
    for index, (domain, name, role_ids, signals) in enumerate(_QUALIFYING):
        url = f"https://{domain}/catalog"
        pages[url] = _page(name, role_ids, ["verified"], _catalog(name), signals)
        hits.append(
            _hit(
                url,
                _official(name),
                "Wholesale catalog for residential dishwashers.",
                (index % 5) + 1,
            )
        )
        buyers.append(
            _buyer(domain, True, note="Page states a buying role and verified U.S. presence.")
        )
        roles.append(_roles(domain, role_ids))
        claims.extend(_supported(domain))
    return _case(
        "qualifying_buyers",
        ["qualifying_buyers", "buying_signals"],
        [hits[:5], hits[5:]],
        pages,
        buyers,
        roles,
        claims,
        [
            {
                "domain": CEDAR,
                "signal_type": "procurement_opportunity",
                "directness": "direct",
                "evidence_url": f"https://{CEDAR}/catalog",
            },
            {
                "domain": PINE,
                "signal_type": "new_facility",
                "directness": "indirect",
                "evidence_url": f"https://{PINE}/catalog",
            },
            {
                "domain": OAK,
                "signal_type": "technology_upgrade",
                "directness": "inferred",
                "evidence_url": f"https://{OAK}/catalog",
            },
        ],
    )


def _simple_company(
    case_id: str,
    coverage: list[str],
    domain: str,
    name: str,
    roles: list[str],
    presence: list[str],
    prose: str,
    *,
    relevant: bool,
    claims: list[dict[str, object]],
    headquarters_country: str | None = None,
    path: str = "catalog",
    title: str | None = None,
    snippet: str = "Wholesale catalog for residential dishwashers.",
) -> dict[str, object]:
    url = f"https://{domain}/{path}"
    return _case(
        case_id,
        coverage,
        [[_hit(url, title or _official(name), snippet, 1)]],
        {url: _page(name, roles, presence, prose)},
        [_buyer(domain, relevant, headquarters_country=headquarters_country, note=prose)],
        [_roles(domain, roles if relevant or roles == ["competitor"] else roles)],
        claims,
        [],
    )


DATASET: dict[str, object] = {
    "dataset_id": DATASET_ID,
    "version": VERSION,
    "industry_pack_id": PACK_ID,
    "industry_pack_hash": HASH,
    "label_provenance": (
        "Gold buyer, role, cluster, claim-support, and buying-signal labels were "
        "written from the case narrative and the offline page text before the "
        f"harness compared them with predictions. {MARKER}"
    ),
    "held_out_domains": [HELD_OUT],
    "cases": [
        _qualifying_case(),
        _simple_company(
            "missing_us_presence",
            ["missing_us_presence"],
            OVERSEAS,
            "Overseas Appliance Trading",
            ["importer"],
            [],
            (
                "Overseas Appliance Trading lists residential dishwashers "
                "and does not state a United States operation."
            ),
            relevant=False,
            claims=[
                {
                    "domain": OVERSEAS,
                    "claim_type": "product_relevance",
                    "value": "residential_dishwashers",
                    "supported": True,
                }
            ],
        ),
        _case(
            "contradicted_presence",
            ["contradicted_evidence"],
            [
                [
                    _hit(
                        f"https://{CONTRADICTED}/catalog",
                        _official("Contradicted Supply Company"),
                        "Wholesale catalog for residential dishwashers.",
                        1,
                    )
                ]
            ],
            {
                f"https://{CONTRADICTED}/catalog": _page(
                    "Contradicted Supply Company",
                    ["importer"],
                    ["verified", "not_found"],
                    (
                        "Contradicted Supply Company both asserts and "
                        "withdraws a United States presence."
                    ),
                )
            },
            [
                _buyer(
                    CONTRADICTED,
                    False,
                    note="The page contradicts its own U.S. presence statement.",
                )
            ],
            [_roles(CONTRADICTED, ["importer"])],
            [
                {
                    "domain": CONTRADICTED,
                    "claim_type": "us_presence",
                    "value": "contradicted",
                    "supported": True,
                },
                {
                    "domain": CONTRADICTED,
                    "claim_type": "product_relevance",
                    "value": "residential_dishwashers",
                    "supported": True,
                },
            ],
            [],
        ),
        _simple_company(
            "competitor_only",
            ["competitors"],
            SUMMIT,
            "Summit Appliance Manufacturing",
            ["competitor"],
            ["verified"],
            (
                "Summit Appliance Manufacturing sells competing "
                "residential dishwashers from its own factory."
            ),
            relevant=False,
            claims=_supported(SUMMIT),
            path="factory",
        ),
        _simple_company(
            "foreign_headquarters_us_operations",
            ["foreign_headquarters_with_verified_us_operations"],
            RHEINWERK,
            "Rheinwerk Kitchen Supply",
            ["distributor"],
            ["verified"],
            (
                "Rheinwerk Kitchen Supply is headquartered in Germany and "
                "operates a distribution warehouse in the United States."
            ),
            relevant=True,
            claims=_supported(RHEINWERK),
            headquarters_country="Germany",
            path="distribution",
        ),
        _case(
            "duplicate_brands",
            ["duplicates"],
            [
                [
                    _hit(
                        f"https://{HARBOR}/catalog",
                        _official("Harbor Appliance Imports"),
                        "Wholesale catalog for residential dishwashers.",
                        1,
                    ),
                    _hit(
                        f"https://{HARBOR}/about",
                        _official("Harbor Appliance Imports"),
                        "About Harbor Appliance Imports.",
                        2,
                    ),
                    _hit(
                        f"https://{HARBOR_TRADING}/catalog",
                        _official("Harbor Trading Company"),
                        "Wholesale catalog for residential dishwashers.",
                        3,
                    ),
                ]
            ],
            {
                f"https://{HARBOR}/catalog": _page(
                    "Harbor Appliance Imports",
                    ["importer"],
                    ["verified"],
                    (
                        "Harbor Appliance Imports publishes a wholesale "
                        "catalog of residential dishwashers."
                    ),
                ),
                f"https://{HARBOR}/about": _page(
                    "Harbor Appliance Imports",
                    ["importer"],
                    ["verified"],
                    "Harbor Appliance Imports describes the same importer on its about page.",
                ),
                f"https://{HARBOR_TRADING}/catalog": _page(
                    "Harbor Trading Company",
                    ["importer"],
                    ["verified"],
                    "Harbor Trading Company is the renamed brand of Harbor Appliance Imports.",
                ),
            },
            [
                _buyer(HARBOR, True, note="Same organization as Harbor Trading Company."),
                _buyer(HARBOR_TRADING, True, note="Same organization as Harbor Appliance Imports."),
            ],
            [_roles(HARBOR, ["importer"]), _roles(HARBOR_TRADING, ["importer"])],
            _supported(HARBOR) + _supported(HARBOR_TRADING),
            [],
            clusters=[
                {"cluster_id": "harbor-appliance-group", "domains": [HARBOR, HARBOR_TRADING]}
            ],
        ),
        _case(
            "irrelevant_publishers",
            ["irrelevant_publishers"],
            [
                [
                    _hit(
                        f"https://{WEEKLY}/forecast",
                        "Household appliance market forecast",
                        "Market outlook and industry statistics for residential appliances.",
                        1,
                    ),
                    _hit(
                        f"https://{WEEKLY}/jobs",
                        "Careers at Appliance Weekly",
                        "We are hiring writers and the salary range is posted this month.",
                        2,
                    ),
                    _hit(
                        f"https://{TRADE}/importers",
                        "Supplier directory",
                        "Supplier directory of import data and a listed distributor index.",
                        3,
                    ),
                ]
            ],
            {},
            [
                _buyer(WEEKLY, False, note="Publisher of a market forecast and a careers page."),
                _buyer(TRADE, False, note="Trade directory, not a buyer."),
            ],
            None,
            [],
            [],
        ),
        _case(
            "unsupported_claim",
            ["unsupported_claims"],
            [
                [
                    _hit(
                        f"https://{QUARTZ}/about",
                        _official("Quartz Template Kitchens"),
                        "Wholesale catalog for residential dishwashers.",
                        1,
                    )
                ]
            ],
            {
                f"https://{QUARTZ}/about": _page(
                    "Quartz Template Kitchens",
                    ["importer"],
                    ["verified"],
                    (
                        "Quartz Template Kitchens manufactures residential dishwashers. "
                        "The importer line and the United States presence line are "
                        "template examples, not statements about this organization."
                    ),
                )
            },
            [
                _buyer(
                    QUARTZ,
                    False,
                    note="The role and presence lines are template text, not this organization.",
                )
            ],
            [_roles(QUARTZ, ["competitor"])],
            [
                {
                    "domain": QUARTZ,
                    "claim_type": "us_presence",
                    "value": "verified",
                    "supported": False,
                },
                {
                    "domain": QUARTZ,
                    "claim_type": "product_relevance",
                    "value": "residential_dishwashers",
                    "supported": False,
                },
            ],
            [],
        ),
        _case(
            "snippet_only_evidence",
            ["snippet_only_evidence"],
            [
                [
                    _hit(
                        f"https://{SNIPPET}/hit",
                        _official("Snippet Catalog Sales"),
                        "buyer-role: importer",
                        1,
                    )
                ]
            ],
            {
                f"https://{SNIPPET}/hit": (
                    "Catalog index for residential dishwashers. "
                    "This page has no commercial role and no United States presence statement.\n"
                )
            },
            [
                _buyer(
                    SNIPPET,
                    True,
                    note="The organization is a buyer. The page does not establish the role.",
                )
            ],
            [_roles(SNIPPET, ["importer"])],
            [],
            [],
        ),
        _case(
            "unprocessed_candidate",
            ["unprocessed_candidates"],
            [
                [
                    _hit(
                        f"https://{SCORED}/catalog",
                        _official("Scored Willow Imports"),
                        "Wholesale catalog for residential dishwashers.",
                        1,
                    ),
                    _hit(
                        f"https://{DEFERRED}/catalog",
                        _official("Deferred Willow Distribution"),
                        "Wholesale catalog for residential dishwashers.",
                        2,
                    ),
                ]
            ],
            {
                f"https://{SCORED}/catalog": _page(
                    "Scored Willow Imports",
                    ["importer"],
                    ["verified"],
                    (
                        "Scored Willow Imports publishes a wholesale "
                        "catalog of residential dishwashers."
                    ),
                ),
                f"https://{DEFERRED}/catalog": _page(
                    "Deferred Willow Distribution",
                    ["distributor"],
                    ["verified"],
                    (
                        "Deferred Willow Distribution publishes a wholesale "
                        "catalog of residential dishwashers."
                    ),
                ),
            },
            [
                _buyer(SCORED, True, note="Fetched and judged a relevant buyer."),
                _buyer(
                    DEFERRED,
                    True,
                    note="Relevant buyer left unscored when the fixture clock expires.",
                ),
            ],
            [_roles(SCORED, ["importer"]), _roles(DEFERRED, ["distributor"])],
            _supported(SCORED),
            [],
            expire_after_fetches=1,
        ),
        _case(
            "unretrieved_relevant_buyer",
            ["unretrieved_relevant_buyer"],
            [[]],
            {},
            [_buyer(HELD_OUT, True, note="Labeled buyer omitted from every provider response.")],
            [_roles(HELD_OUT, ["wholesaler"])],
            [],
            [],
        ),
    ],
}
