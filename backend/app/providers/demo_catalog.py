"""Checked-in pages for the local dashboard demonstration.

The search provider returns these URLs. They are fixture output, not a
user-supplied company list and not live discovery.
"""

from __future__ import annotations

DEMO_PRODUCT_DESCRIPTION = (
    "Residential dishwashers for sale to United States importers, "
    "distributors, and wholesalers."
)


def _page(*lines: str) -> str:
    return "\n".join(lines) + "\n"


_HARBOR = _page(
    "company-name: Harbor Appliance Imports",
    "buyer-role: importer",
    "us-presence: verified",
    "product-attribute: residential_dishwashers",
    "region: CA",
    "buying-signal: direct|2026-03-01|procurement_opportunity|"
    "Open solicitation for residential dishwashers",
    "Harbor Appliance Imports is a United States importer of residential dishwashers.",
)

_RHEINWERK = _page(
    "company-name: Rheinwerk Kitchen Supply",
    "headquarters: Germany",
    "buyer-role: distributor",
    "us-presence: verified",
    "product-attribute: residential_dishwashers",
    "region: NY",
    "buying-signal: direct|2026-02-11|product_portfolio_expansion|"
    "United States distribution agreement for residential dishwashers",
    "Rheinwerk Kitchen Supply is headquartered in Germany. "
    "Its United States commercial activity includes a distribution agreement "
    "for residential dishwashers.",
)

_NORTHLINE = _page(
    "company-name: Northline Appliance Supply",
    "buyer-role: distributor",
    "us-presence: verified",
    "product-attribute: residential_dishwashers",
    "region: IL",
    "buying-signal: indirect|2026-01-20|infrastructure_expansion|"
    "Warehouse expansion serving appliance dealers",
    "Northline Appliance Supply distributes residential dishwashers in the United States.",
)

_OVERSEAS = _page(
    "company-name: Overseas Appliance Trading",
    "buyer-role: importer",
    "product-attribute: residential_dishwashers",
    "region: CA",
    "buying-signal: direct|2026-01-08|procurement_opportunity|"
    "Open solicitation for residential dishwashers",
    "Overseas Appliance Trading imports residential dishwashers. "
    "No United States market presence is stated.",
)

_SUMMIT = _page(
    "company-name: Summit Appliance Manufacturing",
    "buyer-role: competitor",
    "us-presence: verified",
    "product-attribute: residential_dishwashers",
    "Summit Appliance Manufacturing manufactures residential dishwashers "
    "in the United States.",
)

_CONTESTED = _page(
    "company-name: Contested Supply Co",
    "buyer-role: importer",
    "us-presence: verified",
    "us-presence: not_found",
    "product-attribute: residential_dishwashers",
    "region: NY",
    "buying-signal: direct|2026-03-04|procurement_opportunity|"
    "Open solicitation for residential dishwashers",
    "Contested Supply Co publishes conflicting United States presence statements.",
)

_ATLAS = _page(
    "company-name: Atlas Trade Desk",
    "buyer-role: wholesaler",
    "us-presence: not_found",
    "product-attribute: residential_dishwashers",
    "region: TX",
    "buying-signal: direct|2025-11-02|request_for_proposal|"
    "Request for residential dishwasher supply",
    "Atlas Trade Desk is a wholesaler. "
    "The source records that United States presence was not found.",
)

DEMO_PAGES: dict[str, str] = {
    "https://importer.example/catalog": _HARBOR,
    "https://rheinwerk.example/us": _RHEINWERK,
    "https://northline.example/line": _NORTHLINE,
    "https://overseas.example/about": _OVERSEAS,
    "https://summit.example/factory": _SUMMIT,
    "https://contested.example/about": _CONTESTED,
    "https://atlas.example/about": _ATLAS,
}

DEMO_SEARCH_BATCHES: tuple[tuple[tuple[str, str, str], ...], ...] = (
    (
        (
            "https://importer.example/catalog",
            "Harbor Appliance Imports",
            "United States importer of residential dishwashers.",
        ),
        (
            "https://rheinwerk.example/us",
            "Rheinwerk Kitchen Supply",
            "German headquarters with United States distribution.",
        ),
        (
            "https://northline.example/line",
            "Northline Appliance Supply",
            "United States appliance distributor.",
        ),
        (
            "https://overseas.example/about",
            "Overseas Appliance Trading",
            "Importer page without a United States presence statement.",
        ),
        (
            "https://summit.example/factory",
            "Summit Appliance Manufacturing",
            "Manufacturer of residential dishwashers.",
        ),
    ),
    (
        (
            "https://contested.example/about",
            "Contested Supply Co",
            "Conflicting statements about United States presence.",
        ),
        (
            "https://atlas.example/about",
            "Atlas Trade Desk",
            "Wholesaler page where United States presence was not found.",
        ),
    ),
)


def demo_search_batch(call_index: int) -> tuple[tuple[str, str, str], ...]:
    """Return one offline search page. Later calls add no new companies."""
    if call_index < 0 or call_index >= len(DEMO_SEARCH_BATCHES):
        return ()
    return DEMO_SEARCH_BATCHES[call_index]


def demo_page(url: str) -> str:
    """Return the checked-in page for a demo URL, or a page with no claims."""
    return DEMO_PAGES.get(url, "offline fixture page")
