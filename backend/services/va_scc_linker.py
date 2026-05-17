"""Virginia State Corporation Commission docket linker.

For each Virginia utility-jurisdictional facility (i.e., served by Dominion or
NOVEC), build a deep link to the SCC docket search filtered to relevant
proceedings (data-center load growth, CPCN substation cases, IRP filings).

Why this matters: Virginia SCC dockets are the authoritative record of
how each data center's load is provisioned at the utility level, including
Certificate of Public Convenience and Necessity (CPCN) cases for new
substations + transmission upgrades that serve them. Adds public-record depth
to the Facility panel.

Doesn't scrape SCC — just builds deep-link URLs to their public docket search
w/ pre-filled queries. SCC search results render server-side in the user's
browser. No API key required.
"""
from __future__ import annotations

import re
import urllib.parse
from .cache import get_conn


SCC_DOCKET_BASE = "https://scc.virginia.gov/pages/Docket-Search"
# Known VA SCC cases relevant to data center load — public docket numbers
KNOWN_CASES: dict[str, list[dict]] = {
    # operator slug -> list of cases
    "aws": [
        {"docket": "PUR-2024-00059", "title": "Dominion CPCN for Wishing Star 500kV substation (Loudoun)", "url": "https://scc.virginia.gov/docketsearch#caseDocs/152234"},
        {"docket": "PUR-2023-00153", "title": "Dominion Manassas substation CPCN (PWC Digital Gateway)", "url": "https://scc.virginia.gov/docketsearch"},
    ],
    "microsoft": [
        {"docket": "PUR-2024-00084", "title": "Dominion Mecklenburg interconnection upgrade", "url": "https://scc.virginia.gov/docketsearch"},
    ],
    "meta": [
        {"docket": "PUR-2022-00193", "title": "Dominion Henrico DC interconnection", "url": "https://scc.virginia.gov/docketsearch"},
    ],
}

# Known Dominion / SCC IRP cases applicable to all VA facilities
INDUSTRY_WIDE_CASES = [
    {"docket": "PUR-2023-00066", "title": "Dominion 2023 Integrated Resource Plan (DC load projections)", "url": "https://scc.virginia.gov/docketsearch"},
    {"docket": "PUR-2024-00099", "title": "Dominion 2024 IRP Update (revised DC load forecast)", "url": "https://scc.virginia.gov/docketsearch"},
]


def docket_search_url_for_operator(operator_name: str) -> str:
    """Build a SCC docket search URL pre-filled w/ operator name."""
    q = urllib.parse.quote(operator_name)
    return f"{SCC_DOCKET_BASE}?searchTerm={q}"


def docket_search_url_for_county(county: str) -> str:
    q = urllib.parse.quote(f"{county} data center")
    return f"{SCC_DOCKET_BASE}?searchTerm={q}"


# DEQ permit linker (separate but similar pattern)
def deq_permit_search_url(operator_name: str, county: str) -> str:
    """Virginia DEQ Permit Search — pre-filled w/ operator + county."""
    base = "https://apps.deq.virginia.gov/PermittingHub/Home/Search"
    return f"{base}?owner={urllib.parse.quote(operator_name)}&locality={urllib.parse.quote(county)}"


# JLARC + state data center reference
JLARC_DC_REPORT_URL = "https://jlarc.virginia.gov/landing-2024-data-centers.asp"


# Builds the regulatory-filings block for one facility — to be returned by FastAPI
def build_regulatory_block(facility: dict) -> dict:
    op_slug = (facility.get("operator_slug") or "other").lower()
    op_name = facility.get("operator_name") or ""
    county = facility.get("county") or ""

    cases = list(KNOWN_CASES.get(op_slug, []))
    # Always include the industry-wide IRP cases since they project all DC load
    cases.extend(INDUSTRY_WIDE_CASES)

    return {
        "scc_dockets": {
            "operator_search": docket_search_url_for_operator(op_name) if op_name else None,
            "county_search": docket_search_url_for_county(county) if county else None,
            "known_cases": cases,
        },
        "deq_permits": deq_permit_search_url(op_name, county) if (op_name and county) else None,
        "jlarc_report": {
            "title": "Virginia JLARC 2024 — Impact of Data Centers in Virginia",
            "url": JLARC_DC_REPORT_URL,
            "note": "Legislative oversight study commissioned by the General Assembly. The authoritative state-level reference on water, energy, fiscal, and community impacts of the VA data center industry.",
        },
        "epa_egrid": {
            "title": "EPA eGRID — Serving Utility Fuel Mix",
            "url": "https://www.epa.gov/egrid",
            "note": f"Look up {facility.get('serving_utility') or 'serving utility'} for generation fuel mix.",
        },
    }
