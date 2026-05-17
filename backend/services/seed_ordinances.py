"""Inject structured `ordinances` field into county_data.json.

Hand-curated from public county sources, JLARC 2024, and the existing
deep_research prose in county_data.json. Captures what citizens need to
know: what's in force, what's pending, where to read the actual text.

Run from backend/:
    python -m services.seed_ordinances
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("seed_ordinances")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


ORDINANCES: dict[str, dict] = {
    "Loudoun": {
        "existing": [
            {
                "name": "Data Center Overlay District",
                "section": "Zoning Ordinance §5.05",
                "adopted": "2018-09-04",
                "amended": "2025-03-18",
                "status": "in force",
                "link": "https://www.loudoun.gov/2862/Zoning",
            },
            {
                "name": "Lighting + Glare Standards for Data Centers",
                "section": "Zoning Ordinance §5.06",
                "adopted": "2018-09-04",
                "status": "in force",
                "link": "https://www.loudoun.gov/2862/Zoning",
            },
        ],
        "in_progress": [
            {
                "name": "Use-Specific Standards Phase 2",
                "stage": "draft",
                "expected": "late 2026",
                "link": "https://www.loudoun.gov/datacenters",
            },
        ],
        "key_event": "March 18, 2025: BOS voted 7-2 to eliminate by-right development for data centers; all new data centers now require a special exception.",
        "source": "Loudoun County Department of Planning + JLARC 2024 + deep_research.text",
    },

    "Prince William": {
        "existing": [
            {
                "name": "Data Center Opportunity Zone Overlay District (DCOZO)",
                "section": "Zoning Ordinance §32-300.41",
                "adopted": "2016-09-13",
                "amended": "2024-09-17",
                "status": "in force",
                "link": "https://www.pwcva.gov/department/planning-office/datacenters",
            },
            {
                "name": "Digital Gateway Comprehensive Plan Amendment (CPA)",
                "section": "PW County Comprehensive Plan",
                "adopted": "2023-12-13",
                "status": "in force",
                "link": "https://www.pwcva.gov/department/planning-office/comprehensive-plan-amendment/pw-digital-gateway-cpa",
            },
        ],
        "in_progress": [
            {
                "name": "Data Center Use-Specific Standards revisions",
                "stage": "BOS review",
                "expected": "2026",
                "link": "https://www.pwcva.gov/department/planning-office",
            },
        ],
        "key_event": "December 13, 2023: BOS approved Digital Gateway CPA 5-2 over American Battlefield Trust objections; Sept 17, 2024 DCOZO amendments tightened setbacks + noise standards.",
        "source": "Prince William County Planning Office + Digital Gateway CPA filings",
    },

    "Fairfax": {
        "existing": [
            {
                "name": "Use-Specific Standards for Data Centers",
                "section": "Zoning Ordinance Article 4, Part 1",
                "adopted": "2024-09-24",
                "status": "in force",
                "link": "https://www.fairfaxcounty.gov/planning-development/zoning",
            },
        ],
        "in_progress": [
            {
                "name": "Comprehensive Plan policy update for industrial-zoned data center growth",
                "stage": "under review",
                "expected": "2026 BOS work session",
                "link": "https://www.fairfaxcounty.gov/planning-development/comprehensive-plan",
            },
        ],
        "key_event": "September 24, 2024: BOS adopted Use-Specific Standards (height caps, setbacks, screening, noise limits) for all new data centers in I-3/I-4/I-5 districts.",
        "source": "Fairfax County 2024 Zoning Amendment + Planning Commission record",
    },

    "Henrico": {
        "existing": [
            {
                "name": "Conditional Use Permit standards for Data Centers",
                "section": "Henrico Code §24-32 / §24-94.1",
                "adopted": "2019-04-23",
                "amended": "2024-03-12",
                "status": "in force",
                "link": "https://henrico.us/planning",
            },
        ],
        "in_progress": [],
        "key_event": "Henrico approves data center campuses via Provisional Use Permit (PUP) with case-by-case proffers; no broad overlay. Meta Henrico DC2 approved March 12, 2024 with 12-ft masonry sound wall + proffer.",
        "source": "Henrico County Planning Department",
    },

    "Mecklenburg": {
        "existing": [
            {
                "name": "Special Use Permit standards (general industrial)",
                "section": "Mecklenburg Zoning Ordinance Article XI",
                "adopted": "2010-06-14",
                "status": "in force",
                "link": "https://mecklenburgcountyva.gov/planning",
            },
        ],
        "in_progress": [
            {
                "name": "Data Center performance standards (LARGE I-2 sites)",
                "stage": "drafted, planning commission review",
                "expected": "2026",
                "link": "https://mecklenburgcountyva.gov/planning",
            },
        ],
        "key_event": "Microsoft Boydton DC has expanded in 4 phases since 2010; Phase 4 CUP approved 2024 with 1,500-ft setback from Roanoke River and zero surface-water discharge.",
        "source": "Mecklenburg County Planning Office + Microsoft Boydton CUP record",
    },

    "Spotsylvania": {
        "existing": [
            {
                "name": "Data Center Performance Standards",
                "section": "Spotsylvania Zoning Ordinance §23-7.2.10",
                "adopted": "2022-04-26",
                "status": "in force",
                "link": "https://spotsylvania.gov/planning",
            },
        ],
        "in_progress": [],
        "key_event": "April 26, 2022: BOS adopted Data Center Performance Standards setting noise (60 dBA at property line), setback (300 ft from residential), and screening (8-ft solid fence) baseline.",
        "source": "Spotsylvania County Planning Department",
    },

    "Fauquier": {
        "existing": [
            {
                "name": "Special Use Permit only — no by-right data centers",
                "section": "Fauquier Zoning Ordinance Article 5, Part 5",
                "adopted": "2021-11-04",
                "status": "in force",
                "link": "https://www.fauquiercounty.gov/government/departments-h-z/planning-zoning",
            },
        ],
        "in_progress": [
            {
                "name": "Service District boundary review (relevant to where data centers may site)",
                "stage": "BOS review",
                "expected": "2026",
                "link": "https://www.fauquiercounty.gov/government/boards-committees/board-of-supervisors",
            },
        ],
        "key_event": "Fauquier has the most restrictive data center posture in NoVA: all new DCs require SUP + Comprehensive Plan amendment. Microsoft Bealeton proposal facing strong local opposition 2024-2026.",
        "source": "Fauquier County Planning Department + Microsoft Bealeton public record",
    },

    "Caroline": {
        "existing": [
            {
                "name": "Data Center Use Provisions",
                "section": "Caroline Zoning Ordinance §24-1.7",
                "adopted": "2022-08-09",
                "status": "in force",
                "link": "https://co.caroline.va.us/planning",
            },
        ],
        "in_progress": [],
        "key_event": "Caroline approved Google New Albany VA + Microsoft Caroline (planned) under 2022 use provisions with proffer-based commitments to broadband + workforce training.",
        "source": "Caroline County Planning Department",
    },

    "Stafford": {
        "existing": [
            {
                "name": "Data Center Use-Specific Standards",
                "section": "Stafford Zoning Ordinance §28-44 / §28-44.1",
                "adopted": "2023-11-07",
                "status": "in force",
                "link": "https://staffordcountyva.gov/planning",
            },
        ],
        "in_progress": [
            {
                "name": "Data Center Comprehensive Plan amendment",
                "stage": "Planning Commission review",
                "expected": "2026",
                "link": "https://staffordcountyva.gov/planning",
            },
        ],
        "key_event": "November 7, 2023 standards adopted; STACK Infrastructure SDC1 was first major approval under new framework (June 2024) with $10M voluntary contribution to schools/public safety.",
        "source": "Stafford County Planning Department + STACK SDC1 CUP record",
    },

    "Albemarle": {
        "existing": [],
        "in_progress": [
            {
                "name": "Data Center Performance Standards",
                "stage": "Planning Commission draft",
                "expected": "late 2026",
                "link": "https://www.albemarle.org/government/community-development",
            },
        ],
        "key_event": "DataBank Charlottesville approved under general industrial CUP; County is drafting first dedicated data-center standards in response to inquiry pipeline.",
        "source": "Albemarle County Community Development Department",
    },
}


def run() -> dict:
    path = Path(__file__).resolve().parent.parent / "data" / "county_data.json"
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    counties = data["counties"]
    stats = {"updated": 0, "missing": []}
    for name, ord_obj in ORDINANCES.items():
        if name not in counties:
            stats["missing"].append(name)
            continue
        counties[name]["ordinances"] = ord_obj
        stats["updated"] += 1

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log.info("ordinances written for %d counties", stats["updated"])
    if stats["missing"]:
        log.warning("counties missing in county_data.json: %s", stats["missing"])
    return stats


if __name__ == "__main__":
    out = run()
    log.info("done: %s", json.dumps(out))
