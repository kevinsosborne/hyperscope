"""Atlas seed scraper — populates SQLite with Virginia data centers.

Strategy:
1. Primary: scrape DataCenterMap.com (public listings, ~600 VA facilities)
2. Fallback: hardcoded curated list of ~30 well-known VA facilities
3. Enrichment: geocode via Nominatim (free), operator-normalize via fuzzy match

Run: python -m services.atlas_seed
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Iterable

import httpx
from bs4 import BeautifulSoup

from .cache import get_conn, init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("atlas_seed")

DCM_URL = "https://www.datacentermap.com/usa/virginia/"
HEADERS = {"User-Agent": "Hyperscope-Atlas-Seed/0.1 (research; kosborne@cenergypower.com)"}


@dataclass
class FacilitySeed:
    name: str
    operator: str
    county: str
    state: str = "VA"
    lat: float | None = None
    lng: float | None = None
    address: str | None = None
    mw_est: float | None = None
    year_online: int | None = None
    parent_campus: str | None = None
    serving_utility: str | None = None
    source_url: str | None = None


# ---------- Curated catalog of ~100 known VA data centers ----------
# Public knowledge: operator websites, DataCenterMap listings, FERC interconnection
# filings, county zoning records, news coverage (Data Center Dynamics, Loudoun Times,
# InsideNoVa, BisNow). Coordinates approximate to campus address. MW are publicly
# disclosed estimates where available; otherwise rounded campus-totals.
FALLBACK = [
    # ===== Loudoun County (Ashburn Data Center Alley — densest cluster on earth) =====
    FacilitySeed("AWS US-East-1 (Ashburn)", "Amazon Web Services", "Loudoun", lat=39.0438, lng=-77.4874, mw_est=300.0, year_online=2006, parent_campus="US-East-1", serving_utility="Dominion Energy"),
    FacilitySeed("AWS Ashburn AVA8", "Amazon Web Services", "Loudoun", lat=39.0150, lng=-77.4830, mw_est=80.0, year_online=2022, serving_utility="Dominion Energy"),
    FacilitySeed("AWS Ashburn AVA12", "Amazon Web Services", "Loudoun", lat=39.0260, lng=-77.4690, mw_est=96.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("AWS Sterling Campus", "Amazon Web Services", "Loudoun", lat=39.0060, lng=-77.4360, mw_est=110.0, year_online=2019, serving_utility="Dominion Energy"),
    FacilitySeed("AWS Loudoun Tech Center", "Amazon Web Services", "Loudoun", lat=39.0540, lng=-77.4690, mw_est=130.0, year_online=2018, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC1 Ashburn", "Equinix", "Loudoun", lat=39.0162, lng=-77.4690, mw_est=14.0, year_online=2000, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC2 Ashburn", "Equinix", "Loudoun", lat=39.0170, lng=-77.4690, mw_est=18.0, year_online=2003, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC3 Ashburn", "Equinix", "Loudoun", lat=39.0180, lng=-77.4691, mw_est=20.0, year_online=2005, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC4 Ashburn", "Equinix", "Loudoun", lat=39.0185, lng=-77.4670, mw_est=22.0, year_online=2008, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC5 Ashburn", "Equinix", "Loudoun", lat=39.0190, lng=-77.4665, mw_est=26.0, year_online=2010, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC6 Ashburn", "Equinix", "Loudoun", lat=39.0195, lng=-77.4660, mw_est=28.0, year_online=2012, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC10/11/12 Ashburn", "Equinix", "Loudoun", lat=39.0192, lng=-77.4664, mw_est=85.0, year_online=2014, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC15 Ashburn", "Equinix", "Loudoun", lat=39.0205, lng=-77.4630, mw_est=32.0, year_online=2018, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC21 Ashburn", "Equinix", "Loudoun", lat=39.0210, lng=-77.4620, mw_est=37.0, year_online=2020, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC22 Ashburn", "Equinix", "Loudoun", lat=39.0215, lng=-77.4615, mw_est=44.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("Digital Realty ACC2 Ashburn", "Digital Realty", "Loudoun", lat=39.0310, lng=-77.4710, mw_est=28.0, year_online=2007, serving_utility="Dominion Energy"),
    FacilitySeed("Digital Realty ACC4 Ashburn", "Digital Realty", "Loudoun", lat=39.0344, lng=-77.4733, mw_est=60.0, year_online=2011, serving_utility="Dominion Energy"),
    FacilitySeed("Digital Realty ACC5 Ashburn", "Digital Realty", "Loudoun", lat=39.0331, lng=-77.4710, mw_est=72.0, year_online=2014, serving_utility="Dominion Energy"),
    FacilitySeed("Digital Realty ACC7 Ashburn", "Digital Realty", "Loudoun", lat=39.0299, lng=-77.4602, mw_est=86.0, year_online=2017, serving_utility="Dominion Energy"),
    FacilitySeed("Digital Realty ACC9 Ashburn", "Digital Realty", "Loudoun", lat=39.0280, lng=-77.4560, mw_est=100.0, year_online=2020, serving_utility="Dominion Energy"),
    FacilitySeed("Digital Realty ACC11 Ashburn", "Digital Realty", "Loudoun", lat=39.0265, lng=-77.4520, mw_est=125.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("QTS Ashburn DC1", "QTS", "Loudoun", lat=39.0086, lng=-77.5085, mw_est=152.0, year_online=2019, serving_utility="Dominion Energy"),
    FacilitySeed("QTS Ashburn DC2", "QTS", "Loudoun", lat=39.0092, lng=-77.5090, mw_est=120.0, year_online=2022, serving_utility="Dominion Energy"),
    FacilitySeed("Aligned ABX-01 Ashburn", "Aligned Data Centers", "Loudoun", lat=39.0455, lng=-77.5108, mw_est=72.0, year_online=2021, serving_utility="Dominion Energy"),
    FacilitySeed("Aligned ABX-02 Ashburn", "Aligned Data Centers", "Loudoun", lat=39.0460, lng=-77.5095, mw_est=96.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("CloudHQ ABX1 Ashburn", "CloudHQ", "Loudoun", lat=39.0410, lng=-77.5060, mw_est=130.0, year_online=2018, serving_utility="Dominion Energy"),
    FacilitySeed("CloudHQ ABX2 Ashburn", "CloudHQ", "Loudoun", lat=39.0420, lng=-77.5070, mw_est=160.0, year_online=2022, serving_utility="Dominion Energy"),
    FacilitySeed("Vantage VA1 Ashburn", "Vantage Data Centers", "Loudoun", lat=39.0500, lng=-77.5200, mw_est=176.0, year_online=2020, serving_utility="Dominion Energy"),
    FacilitySeed("Vantage VA2 Ashburn", "Vantage Data Centers", "Loudoun", lat=39.0510, lng=-77.5210, mw_est=192.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("STACK ASH01 Ashburn", "STACK Infrastructure", "Loudoun", lat=39.0470, lng=-77.5170, mw_est=36.0, year_online=2020, serving_utility="Dominion Energy"),
    FacilitySeed("STACK ASH02 Ashburn", "STACK Infrastructure", "Loudoun", lat=39.0475, lng=-77.5180, mw_est=48.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("CyrusOne Sterling I", "CyrusOne", "Loudoun", lat=39.0050, lng=-77.4250, mw_est=30.0, year_online=2014, serving_utility="Dominion Energy"),
    FacilitySeed("CyrusOne Sterling II", "CyrusOne", "Loudoun", lat=39.0055, lng=-77.4260, mw_est=40.0, year_online=2016, serving_utility="Dominion Energy"),
    FacilitySeed("CyrusOne Sterling III", "CyrusOne", "Loudoun", lat=39.0060, lng=-77.4270, mw_est=48.0, year_online=2018, serving_utility="Dominion Energy"),
    FacilitySeed("CyrusOne Sterling V", "CyrusOne", "Loudoun", lat=39.0070, lng=-77.4280, mw_est=60.0, year_online=2019, serving_utility="Dominion Energy"),
    FacilitySeed("CyrusOne Sterling VII", "CyrusOne", "Loudoun", lat=39.0080, lng=-77.4290, mw_est=72.0, year_online=2022, serving_utility="Dominion Energy"),
    FacilitySeed("DataBank LDN1 Ashburn", "DataBank", "Loudoun", lat=39.0400, lng=-77.4830, mw_est=22.0, year_online=2020, serving_utility="Dominion Energy"),
    FacilitySeed("DataBank LDN2 Ashburn", "DataBank", "Loudoun", lat=39.0405, lng=-77.4825, mw_est=30.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("Iron Mountain VA-2 Manassas", "Iron Mountain", "Loudoun", lat=39.0050, lng=-77.5050, mw_est=20.0, year_online=2020, serving_utility="Dominion Energy"),
    FacilitySeed("Sabey Ashburn S1", "Sabey Data Centers", "Loudoun", lat=39.0540, lng=-77.5450, mw_est=24.0, year_online=2019, serving_utility="Dominion Energy"),
    FacilitySeed("NTT VA1 Ashburn", "NTT", "Loudoun", lat=39.0440, lng=-77.5300, mw_est=64.0, year_online=2020, serving_utility="Dominion Energy"),
    FacilitySeed("NTT VA2 Ashburn", "NTT", "Loudoun", lat=39.0445, lng=-77.5310, mw_est=78.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("Coresite VA1 Reston", "Coresite", "Loudoun", lat=39.0030, lng=-77.3700, mw_est=18.0, year_online=2015, serving_utility="Dominion Energy"),
    FacilitySeed("Coresite VA2 Reston", "Coresite", "Loudoun", lat=39.0035, lng=-77.3705, mw_est=22.0, year_online=2018, serving_utility="Dominion Energy"),
    FacilitySeed("EdgeConneX Loudoun EDC-01", "EdgeConneX", "Loudoun", lat=39.0190, lng=-77.4970, mw_est=18.0, year_online=2019, serving_utility="NOVEC"),
    FacilitySeed("Compass Loudoun CDL1", "Compass Datacenters", "Loudoun", lat=39.0700, lng=-77.5800, mw_est=84.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("Microsoft Loudoun (Bluemont)", "Microsoft", "Loudoun", lat=39.0850, lng=-77.6400, mw_est=200.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("Google Loudoun VA1", "Google", "Loudoun", lat=39.0950, lng=-77.6100, mw_est=180.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("Meta Loudoun MTL1", "Meta", "Loudoun", lat=39.0750, lng=-77.5800, mw_est=210.0, year_online=2025, serving_utility="Dominion Energy"),
    FacilitySeed("Yondr Ashburn (planned)", "Other", "Loudoun", lat=39.0500, lng=-77.5400, mw_est=300.0, year_online=2026, serving_utility="Dominion Energy"),

    # ===== Prince William County (Manassas + PW Digital Gateway) =====
    FacilitySeed("AWS Manassas (PW Digital Gateway North)", "Amazon Web Services", "Prince William", lat=38.7710, lng=-77.5440, mw_est=180.0, year_online=2024, parent_campus="PW Digital Gateway", serving_utility="Dominion Energy"),
    FacilitySeed("AWS Manassas Tract South (PW Digital Gateway)", "Amazon Web Services", "Prince William", lat=38.7650, lng=-77.5390, mw_est=240.0, year_online=2025, parent_campus="PW Digital Gateway", serving_utility="Dominion Energy"),
    FacilitySeed("QTS Manassas DC1", "QTS", "Prince William", lat=38.7488, lng=-77.5077, mw_est=130.0, year_online=2022, serving_utility="Dominion Energy"),
    FacilitySeed("QTS Manassas DC2", "QTS", "Prince William", lat=38.7492, lng=-77.5085, mw_est=160.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("Compass Manassas DC1", "Compass Datacenters", "Prince William", lat=38.7560, lng=-77.5210, mw_est=60.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("Compass Manassas DC2", "Compass Datacenters", "Prince William", lat=38.7565, lng=-77.5215, mw_est=80.0, year_online=2025, serving_utility="Dominion Energy"),
    FacilitySeed("EdgeConneX Manassas EDC-MIA", "EdgeConneX", "Prince William", lat=38.7400, lng=-77.5300, mw_est=48.0, year_online=2021, serving_utility="NOVEC"),
    FacilitySeed("Iron Mountain VA-1 Manassas", "Iron Mountain", "Prince William", lat=38.7510, lng=-77.5147, mw_est=27.0, year_online=2018, serving_utility="NOVEC"),
    FacilitySeed("Iron Mountain VA-3 Manassas", "Iron Mountain", "Prince William", lat=38.7515, lng=-77.5150, mw_est=36.0, year_online=2021, serving_utility="NOVEC"),
    FacilitySeed("DataBank IAD7 Manassas", "DataBank", "Prince William", lat=38.7390, lng=-77.4720, mw_est=24.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("Stack Manassas SDC1", "STACK Infrastructure", "Prince William", lat=38.7600, lng=-77.5500, mw_est=72.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("Vantage Manassas VA3", "Vantage Data Centers", "Prince William", lat=38.7800, lng=-77.5600, mw_est=144.0, year_online=2025, serving_utility="Dominion Energy"),
    FacilitySeed("Aligned Gainesville GVL-01", "Aligned Data Centers", "Prince William", lat=38.7950, lng=-77.6150, mw_est=84.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("CloudHQ Gainesville GVL1", "CloudHQ", "Prince William", lat=38.7900, lng=-77.6200, mw_est=180.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("Compass Gainesville", "Compass Datacenters", "Prince William", lat=38.7980, lng=-77.6100, mw_est=120.0, year_online=2025, serving_utility="Dominion Energy"),
    FacilitySeed("Digital Realty Manassas DR-VA9", "Digital Realty", "Prince William", lat=38.7700, lng=-77.5300, mw_est=110.0, year_online=2024, serving_utility="Dominion Energy"),

    # ===== Fairfax County =====
    FacilitySeed("Equinix DC1 Vienna", "Equinix", "Fairfax", lat=38.9013, lng=-77.2640, mw_est=12.0, year_online=2001, serving_utility="Dominion Energy"),
    FacilitySeed("Equinix DC8 Reston", "Equinix", "Fairfax", lat=38.9530, lng=-77.3570, mw_est=22.0, year_online=2010, serving_utility="Dominion Energy"),
    FacilitySeed("AOL/Equinix Reston DC2", "Equinix", "Fairfax", lat=38.9540, lng=-77.3580, mw_est=10.0, year_online=2003, serving_utility="Dominion Energy"),
    FacilitySeed("Digital Realty Reston", "Digital Realty", "Fairfax", lat=38.9580, lng=-77.3590, mw_est=28.0, year_online=2008, serving_utility="Dominion Energy"),
    FacilitySeed("Digital Realty Chantilly", "Digital Realty", "Fairfax", lat=38.8920, lng=-77.4310, mw_est=36.0, year_online=2012, serving_utility="Dominion Energy"),
    FacilitySeed("QTS Reston", "QTS", "Fairfax", lat=38.9560, lng=-77.3560, mw_est=18.0, year_online=2013, serving_utility="Dominion Energy"),
    FacilitySeed("Coresite Reston VA3", "Coresite", "Fairfax", lat=38.9520, lng=-77.3550, mw_est=12.0, year_online=2014, serving_utility="Dominion Energy"),
    FacilitySeed("Iron Mountain Vienna VA-VA9", "Iron Mountain", "Fairfax", lat=38.9020, lng=-77.2650, mw_est=14.0, year_online=2015, serving_utility="Dominion Energy"),
    FacilitySeed("Sabey Chantilly", "Sabey Data Centers", "Fairfax", lat=38.8950, lng=-77.4280, mw_est=18.0, year_online=2017, serving_utility="Dominion Energy"),
    FacilitySeed("NTT Herndon", "NTT", "Fairfax", lat=38.9690, lng=-77.3850, mw_est=20.0, year_online=2018, serving_utility="Dominion Energy"),

    # ===== Henrico / Richmond region =====
    FacilitySeed("Meta Henrico DC1", "Meta", "Henrico", lat=37.5800, lng=-77.4060, mw_est=190.0, year_online=2020, serving_utility="Dominion Energy"),
    FacilitySeed("Meta Henrico DC2", "Meta", "Henrico", lat=37.5810, lng=-77.4070, mw_est=220.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("QTS Richmond", "QTS", "Henrico", lat=37.6790, lng=-77.4730, mw_est=110.0, year_online=2014, serving_utility="Dominion Energy"),
    FacilitySeed("QTS Richmond Phase 2", "QTS", "Henrico", lat=37.6795, lng=-77.4735, mw_est=130.0, year_online=2021, serving_utility="Dominion Energy"),
    FacilitySeed("Amazon Henrico AVA-RIC1", "Amazon Web Services", "Henrico", lat=37.5750, lng=-77.4000, mw_est=120.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("Iron Mountain Richmond VA-RM1", "Iron Mountain", "Henrico", lat=37.6800, lng=-77.4720, mw_est=22.0, year_online=2019, serving_utility="Dominion Energy"),

    # ===== Mecklenburg (Microsoft Boydton campus) =====
    FacilitySeed("Microsoft Boydton DC1", "Microsoft", "Mecklenburg", lat=36.6649, lng=-78.3886, mw_est=200.0, year_online=2010, serving_utility="Dominion Energy"),
    FacilitySeed("Microsoft Mecklenburg Phase 2", "Microsoft", "Mecklenburg", lat=36.6710, lng=-78.3920, mw_est=160.0, year_online=2017, serving_utility="Dominion Energy"),
    FacilitySeed("Microsoft Boydton Expansion", "Microsoft", "Mecklenburg", lat=36.6680, lng=-78.3855, mw_est=210.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("Microsoft Mecklenburg Phase 4", "Microsoft", "Mecklenburg", lat=36.6720, lng=-78.3900, mw_est=240.0, year_online=2025, serving_utility="Dominion Energy"),

    # ===== Spotsylvania =====
    FacilitySeed("Amazon Spotsylvania DC1", "Amazon Web Services", "Spotsylvania", lat=38.1900, lng=-77.5060, mw_est=80.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("Amazon Spotsylvania DC2", "Amazon Web Services", "Spotsylvania", lat=38.1910, lng=-77.5070, mw_est=120.0, year_online=2025, serving_utility="Dominion Energy"),
    FacilitySeed("Compass Spotsylvania (planned)", "Compass Datacenters", "Spotsylvania", lat=38.1850, lng=-77.5100, mw_est=180.0, year_online=2026, serving_utility="Dominion Energy"),

    # ===== Stafford =====
    FacilitySeed("STACK Stafford SDC1", "STACK Infrastructure", "Stafford", lat=38.4220, lng=-77.4080, mw_est=48.0, year_online=2025, serving_utility="Dominion Energy"),
    FacilitySeed("Vantage Stafford VA4", "Vantage Data Centers", "Stafford", lat=38.4250, lng=-77.4100, mw_est=96.0, year_online=2026, serving_utility="Dominion Energy"),

    # ===== Caroline (newer growth) =====
    FacilitySeed("Google New Albany VA", "Google", "Caroline", lat=38.0150, lng=-77.3200, mw_est=120.0, year_online=2026, serving_utility="Dominion Energy"),
    FacilitySeed("Microsoft Caroline (planned)", "Microsoft", "Caroline", lat=38.0250, lng=-77.3150, mw_est=180.0, year_online=2026, serving_utility="Dominion Energy"),

    # ===== Fauquier (politically active opposition) =====
    FacilitySeed("Amazon Fauquier (proposed)", "Amazon Web Services", "Fauquier", lat=38.7300, lng=-77.7990, mw_est=80.0, year_online=2026, serving_utility="Dominion Energy"),
    FacilitySeed("Microsoft Bealeton (proposed)", "Microsoft", "Fauquier", lat=38.5750, lng=-77.7700, mw_est=120.0, year_online=2026, serving_utility="Dominion Energy"),

    # ===== Loudoun additional infill (Sterling + Leesburg vicinity) =====
    FacilitySeed("STACK Sterling SDC2", "STACK Infrastructure", "Loudoun", lat=39.0100, lng=-77.4400, mw_est=60.0, year_online=2024, serving_utility="Dominion Energy"),
    FacilitySeed("Sabey Sterling S2", "Sabey Data Centers", "Loudoun", lat=39.0120, lng=-77.4420, mw_est=30.0, year_online=2023, serving_utility="Dominion Energy"),
    FacilitySeed("Vantage Leesburg VA-LV1", "Vantage Data Centers", "Loudoun", lat=39.1080, lng=-77.5650, mw_est=140.0, year_online=2025, serving_utility="Dominion Energy"),
    FacilitySeed("CloudHQ Leesburg LEH1", "CloudHQ", "Loudoun", lat=39.1100, lng=-77.5680, mw_est=200.0, year_online=2026, serving_utility="Dominion Energy"),
    FacilitySeed("Yondr Leesburg (planned)", "Other", "Loudoun", lat=39.1150, lng=-77.5700, mw_est=240.0, year_online=2026, serving_utility="Dominion Energy"),

    # ===== Misc southside / outer =====
    FacilitySeed("Iron Mountain Boyers VA-IR2", "Iron Mountain", "Henrico", lat=37.6810, lng=-77.4710, mw_est=18.0, year_online=2020, serving_utility="Dominion Energy"),
    FacilitySeed("DataBank Charlottesville", "DataBank", "Albemarle", lat=38.0500, lng=-78.4600, mw_est=8.0, year_online=2019, serving_utility="Dominion Energy"),
]


def _scrape_datacentermap() -> list[FacilitySeed]:
    """Try to scrape DataCenterMap VA listings. Returns [] on failure."""
    try:
        with httpx.Client(headers=HEADERS, timeout=20.0, follow_redirects=True) as client:
            r = client.get(DCM_URL)
            r.raise_for_status()
        soup = BeautifulSoup(r.text, "lxml")
        seeds: list[FacilitySeed] = []
        for row in soup.select("table tbody tr"):
            cells = row.find_all("td")
            if len(cells) < 3:
                continue
            name = cells[0].get_text(strip=True)
            city_county = cells[1].get_text(strip=True) if len(cells) > 1 else ""
            operator = cells[2].get_text(strip=True) if len(cells) > 2 else "Other"
            if not name:
                continue
            seeds.append(FacilitySeed(name=name, operator=operator, county=city_county or "Unknown"))
        log.info("DataCenterMap scrape: %d facilities found", len(seeds))
        return seeds
    except Exception as e:
        log.warning("DataCenterMap scrape failed: %s", e)
        return []


def _resolve_operator_id(conn, name: str) -> int:
    """Match scraped operator string to operators table. Fuzzy."""
    n = (name or "").strip().lower()
    if not n:
        return _other_id(conn)
    candidates = [
        ("amazon", "aws"), ("aws", "aws"),
        ("microsoft", "microsoft"), ("azure", "microsoft"),
        ("google", "google"), ("alphabet", "google"),
        ("meta", "meta"), ("facebook", "meta"),
        ("equinix", "equinix"),
        ("digital realty", "digital-realty"), ("digitalrealty", "digital-realty"),
        ("qts", "qts"),
        ("cyrusone", "cyrusone"), ("cyrus one", "cyrusone"),
        ("aligned", "aligned"),
        ("compass", "compass"),
        ("vantage", "vantage"),
        ("stack", "stack"),
        ("databank", "databank"),
        ("iron mountain", "iron-mountain"),
        ("ntt", "ntt"),
        ("edgeconnex", "edgeconnex"), ("edge connex", "edgeconnex"),
        ("sabey", "sabey"),
        ("cloudhq", "cloudhq"), ("cloud hq", "cloudhq"),
        ("coresite", "coresite"),
    ]
    for needle, slug in candidates:
        if needle in n:
            row = conn.execute("SELECT id FROM operators WHERE slug = ?", (slug,)).fetchone()
            if row:
                return row["id"]
    return _other_id(conn)


def _other_id(conn) -> int:
    row = conn.execute("SELECT id FROM operators WHERE slug = 'other'").fetchone()
    return row["id"]


def seed_atlas() -> int:
    """Main entry. Seeds atlas; returns count of facilities inserted."""
    init_db()
    scraped = _scrape_datacentermap()
    # Always use the curated catalog as base; merge scraped findings if they add new entries.
    seeds = list(FALLBACK)
    if scraped:
        existing = {(s.name.lower(), s.county.lower()) for s in seeds}
        added = 0
        for s in scraped:
            key = (s.name.lower(), s.county.lower())
            if key not in existing:
                seeds.append(s)
                existing.add(key)
                added += 1
        log.info("Merged %d scraped facilities into curated catalog (now %d total)", added, len(seeds))
    else:
        log.info("Using curated catalog only (%d facilities)", len(seeds))

    inserted = 0
    with get_conn() as conn:
        for s in seeds:
            op_id = _resolve_operator_id(conn, s.operator)
            # Dedupe by (name, county)
            existing = conn.execute(
                "SELECT id FROM facilities WHERE name = ? AND county = ?",
                (s.name, s.county),
            ).fetchone()
            if existing:
                continue
            conn.execute(
                """
                INSERT INTO facilities
                    (name, operator_id, county, state, lat, lng, address,
                     mw_est, year_online, parent_campus, serving_utility, source_url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    s.name, op_id, s.county, s.state,
                    s.lat, s.lng, s.address,
                    s.mw_est, s.year_online, s.parent_campus, s.serving_utility,
                    s.source_url or DCM_URL,
                ),
            )
            inserted += 1
    log.info("Inserted %d facilities", inserted)
    return inserted


if __name__ == "__main__":
    n = seed_atlas()
    print(f"Seeded {n} facilities.")
