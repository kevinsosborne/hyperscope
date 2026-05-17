"""Baxtel data center scraper.

Discovers Virginia data center facilities by scraping baxtel.com using its public sitemap.

Baxtel's web UI shows ~6 facilities per state in static HTML — the rest are paywalled or
client-side-rendered. There is no useful JSON API for the full facility list (the only
public JSON endpoint, /api/listings/geojson, returns ~80 powered-land for-sale listings,
not the full data-center inventory).

Strategy:
1. Pull the sitemap (https://baxtel.com/sitemap.xml.gz — actually served as plain XML,
   ~6 MB) and extract every canonical /data-center/<slug> URL (~10,336 globally).
2. Pre-filter to VA-keyword candidate slugs (~474) — ashburn, sterling, manassas,
   loudoun, virginia, etc.
3. Fetch each candidate page in parallel, extract:
   - name from <h1>
   - street address from the location pill near the page title (`<svg>.../></svg> 12345 Foo St`)
   - lat/lng from mapbox map data attribute `data-maps--spatial-map-center-value="[lng, lat]"`
   - operational status from `<span class='badge badge-operational/under-construction/etc'>`
   - year built from `Year Built: YYYY`
4. Confirm each is in Virginia by lat/lng bbox check (36.5–39.6 N, -83.7 to -75.1 W).
5. Insert into facilities table with is_inventory_only=1, arcgis_source='BAXTEL'.

Note: MW and square footage are paywalled on Baxtel and not extracted here.
"""

from __future__ import annotations

import asyncio
import gzip
import logging
import os
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import httpx

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_ROOT / "data"
DB_PATH = DATA_DIR / "atlas.sqlite"
SITEMAP_LOCAL = DATA_DIR / "baxtel-sitemap.xml"
SITEMAP_URL = "https://baxtel.com/sitemap.xml.gz"  # served decompressed by HTTPS layer

USER_AGENT = "Mozilla/5.0 Hyperscope/1.0"
REQUEST_TIMEOUT = 30.0
CONCURRENCY = 10
REQUESTS_PER_SECOND = 5.0  # modest rate limit

# Slug substrings that suggest a Virginia facility (case insensitive). Keep liberal —
# we always confirm via lat/lng bbox below, so false positives just waste a fetch.
VA_SLUG_KEYWORDS: tuple[str, ...] = (
    "ashburn", "sterling", "manassas", "reston", "richmond", "virginia", "leesburg",
    "herndon", "arlington", "fairfax", "chantilly", "dulles", "vienna", "culpeper",
    "prince-william", "loudoun", "iad", "ascen", "warrenton", "front-royal",
    "stafford", "springfield", "quantico", "tysons", "mclean", "alexandria",
    "remington", "catlett", "gainesville", "haymarket", "bristow", "dumfries",
    "triangle", "spotsylvania", "fredericksburg", "hampton", "newport-news",
    "norfolk", "virginia-beach", "chesapeake", "suffolk", "portsmouth",
    "blacksburg", "roanoke", "lynchburg", "harrisonburg", "winchester",
    "charlottesville", "salem-va", "danville", "petersburg", "merrifield",
    "purcellville", "stafford", "vint", "tysons-corner",
    "ash-", "-ash", "-iad", "dca", "wdc",
)

# Virginia bounding box. Tight enough to exclude Ohio (-83.56 Jeffersonville),
# Kentucky, Tennessee, Maryland (north of ~39.32 along the Potomac), and DC/MD east
# of -77. Loose enough to catch the Cumberland Gap (Lee County is ~36.6 N / -83.7 W).
# VA's actual northern border is 39.47 at the WV panhandle but only ~39.32 along the
# Potomac with MD — we use 39.30 as the safer max to avoid pulling in MD facilities,
# at the cost of missing the few that sit at the WV panhandle (Winchester area which
# is south of 39.30 anyway).
VA_LAT_MIN = 36.55
VA_LAT_MAX = 39.30
VA_LNG_MIN = -83.68
VA_LNG_MAX = -75.24

# Slug substrings that indicate non-Virginia jurisdictions (used as a secondary filter
# even when coordinates fall in the VA bbox — some Baxtel "Maryland campus" rows have
# coordinates that drift across the Potomac).
NON_VA_SLUG_HINTS: tuple[str, ...] = (
    "maryland", "md-campus", "-md-", "washington-dc", "dc-area",
    "west-virginia", "north-carolina", "tennessee",
)

logger = logging.getLogger("baxtel_scrape")


# ---------------------------------------------------------------------------
# Data shape
# ---------------------------------------------------------------------------


@dataclass
class BaxtelFacility:
    slug: str
    url: str
    name: str
    lat: float
    lng: float
    address: str | None = None
    status: str | None = None  # operational | under-construction | planned | etc.
    year_built: int | None = None
    operator_hint: str | None = None  # parsed from slug prefix


# ---------------------------------------------------------------------------
# Sitemap handling
# ---------------------------------------------------------------------------


def _fetch_sitemap(client: httpx.Client) -> str:
    """Return raw XML text. Uses local copy if present."""
    if SITEMAP_LOCAL.exists():
        size = SITEMAP_LOCAL.stat().st_size
        if size > 100_000:  # sanity
            return SITEMAP_LOCAL.read_text(encoding="utf-8")

    logger.info("Fetching sitemap from %s", SITEMAP_URL)
    r = client.get(SITEMAP_URL, headers={"User-Agent": USER_AGENT}, timeout=60.0, follow_redirects=True)
    r.raise_for_status()
    raw = r.content
    # The server claims gzip but httpx auto-decompresses based on content-encoding.
    # If raw still starts with gzip magic (1F 8B), decompress manually.
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    text = raw.decode("utf-8", errors="replace")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SITEMAP_LOCAL.write_text(text, encoding="utf-8")
    return text


def _extract_canonical_dc_urls(sitemap_xml: str) -> list[str]:
    """Return every single-slug /data-center/<slug> URL (no sub-paths)."""
    locs = re.findall(r"<loc>([^<]+)</loc>", sitemap_xml)
    canonical: list[str] = []
    for u in locs:
        if "/data-center/" not in u:
            continue
        tail = u.split("/data-center/", 1)[1]
        if not tail or "/" in tail:  # only single-segment slugs
            continue
        canonical.append(u)
    return canonical


def _filter_va_candidates(urls: Iterable[str]) -> list[str]:
    """Slug-based VA pre-filter. Liberal; coordinate bbox is the final gate."""
    out: list[str] = []
    for u in urls:
        slug = u.rsplit("/", 1)[-1].lower()
        if any(kw in slug for kw in VA_SLUG_KEYWORDS):
            out.append(u)
    return out


# ---------------------------------------------------------------------------
# Page parsing
# ---------------------------------------------------------------------------


_RE_COORDS = re.compile(
    r'data-maps--spatial-map-center-value="\[\s*(-?\d+\.?\d*),\s*(-?\d+\.?\d*)\s*\]"'
)
_RE_H1 = re.compile(r"<h1[^>]*>(.*?)</h1>", re.IGNORECASE | re.DOTALL)
_RE_STRIP_TAGS = re.compile(r"<[^>]+>")
_RE_BADGE_STATUS = re.compile(
    r"<span class='badge badge-([a-z\-]+)'[^>]*>.*?</svg>\s*([^<\n]+?)\s*</span>",
    re.IGNORECASE | re.DOTALL,
)
_RE_YEAR_BUILT = re.compile(r"Year Built\s*:\s*(\d{4})", re.IGNORECASE)
# Address pill: a `rounded-full` span containing a <svg> map-pin then a text node,
# sitting in the page-title row. The SVG class varies (w-5 h-5 or w-5 h-6). For
# Baxtel an address always begins with a street number digit, so we anchor on that
# to avoid catching the "Operational" status text that occupies the same DOM slot
# on paywalled pages without a visible address.
_RE_ADDR = re.compile(
    r'rounded-full[^>]*>\s*<svg[^>]*>.*?</svg>\s*(\d[^<\n]{2,200}?)\s*</span>',
    re.DOTALL,
)


def parse_facility_html(slug: str, url: str, html: str) -> BaxtelFacility | None:
    """Return BaxtelFacility on success, or None if missing required fields."""
    m_coord = _RE_COORDS.search(html)
    if not m_coord:
        return None
    try:
        lng = float(m_coord.group(1))
        lat = float(m_coord.group(2))
    except ValueError:
        return None

    m_h1 = _RE_H1.search(html)
    name = ""
    if m_h1:
        inner = m_h1.group(1)
        # If the h1 was paywalled it'll contain a "Request Dataset" tooltip; the
        # visible text is just the "blur" placeholder. Detect and skip.
        if "Request Dataset" in inner:
            name = ""
        else:
            name = re.sub(r"\s+", " ", _RE_STRIP_TAGS.sub(" ", inner)).strip()
    if not name:
        # Synthesize from slug as a fallback.
        name = " ".join(w.capitalize() for w in slug.split("-"))

    # Address pill
    address: str | None = None
    m_addr = _RE_ADDR.search(html)
    if m_addr:
        addr_raw = re.sub(r"\s+", " ", m_addr.group(1)).strip()
        # Trim trailing parenthetical building tag
        addr_raw = re.sub(r"\s*\(\s*Building.*$", "", addr_raw, flags=re.IGNORECASE)
        address = addr_raw or None

    # Status badge
    status: str | None = None
    m_status = _RE_BADGE_STATUS.search(html)
    if m_status:
        status = m_status.group(2).strip()

    # Year built
    year: int | None = None
    m_year = _RE_YEAR_BUILT.search(html)
    if m_year:
        try:
            year = int(m_year.group(1))
        except ValueError:
            pass

    # Operator hint = first slug token (e.g. "equinix-ashburn-dc3" -> "equinix")
    operator_hint = slug.split("-", 1)[0] if "-" in slug else None

    return BaxtelFacility(
        slug=slug,
        url=url,
        name=name,
        lat=lat,
        lng=lng,
        address=address,
        status=status,
        year_built=year,
        operator_hint=operator_hint,
    )


def in_virginia(lat: float, lng: float) -> bool:
    return VA_LAT_MIN <= lat <= VA_LAT_MAX and VA_LNG_MIN <= lng <= VA_LNG_MAX


def looks_non_va(slug: str, name: str) -> bool:
    s = slug.lower()
    n = (name or "").lower()
    for hint in NON_VA_SLUG_HINTS:
        if hint in s or hint in n:
            return True
    return False


# ---------------------------------------------------------------------------
# Async fetcher
# ---------------------------------------------------------------------------


class RateLimiter:
    def __init__(self, rate_per_sec: float):
        self._interval = 1.0 / rate_per_sec
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if now < self._next:
                await asyncio.sleep(self._next - now)
                now = time.monotonic()
            self._next = max(now, self._next) + self._interval


async def _fetch_one(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    limiter: RateLimiter,
    url: str,
) -> tuple[str, str | None]:
    slug = url.rsplit("/", 1)[-1]
    async with sem:
        await limiter.wait()
        try:
            r = await client.get(url, timeout=REQUEST_TIMEOUT, follow_redirects=True)
            if r.status_code != 200:
                return slug, None
            return slug, r.text
        except Exception as e:
            logger.debug("fetch failed %s: %s", url, e)
            return slug, None


async def fetch_all(urls: list[str]) -> list[BaxtelFacility]:
    """Fetch URLs concurrently, parse, return only VA-bbox facilities."""
    limiter = RateLimiter(REQUESTS_PER_SECOND)
    sem = asyncio.Semaphore(CONCURRENCY)
    facilities: list[BaxtelFacility] = []
    errors = 0
    out_of_bbox = 0

    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
        http2=False,
    ) as client:
        tasks = [_fetch_one(client, sem, limiter, u) for u in urls]
        done = 0
        for coro in asyncio.as_completed(tasks):
            slug, html = await coro
            done += 1
            if done % 50 == 0:
                logger.info(
                    "progress %d/%d (kept=%d, out_of_bbox=%d, errors=%d)",
                    done, len(urls), len(facilities), out_of_bbox, errors,
                )
            if html is None:
                errors += 1
                continue
            url = f"https://baxtel.com/data-center/{slug}"
            fac = parse_facility_html(slug, url, html)
            if not fac:
                continue
            if not in_virginia(fac.lat, fac.lng):
                out_of_bbox += 1
                continue
            if looks_non_va(fac.slug, fac.name):
                out_of_bbox += 1
                continue
            facilities.append(fac)

    logger.info(
        "fetch_all done: kept=%d, out_of_bbox=%d, errors=%d, total=%d",
        len(facilities), out_of_bbox, errors, len(urls),
    )
    return facilities


# ---------------------------------------------------------------------------
# Database insert
# ---------------------------------------------------------------------------


def _haversine_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Quick distance estimate (good enough for dedupe within a few miles)."""
    import math
    R = 3958.756
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(a)))


def insert_facilities(
    facilities: list[BaxtelFacility],
    *,
    db_path: Path = DB_PATH,
    dedupe_radius_miles: float = 0.10,  # ~530 ft — true dupes only
) -> tuple[int, int]:
    """Insert new facilities. Returns (inserted, skipped).

    Dedupe rule: skip if an existing row has matching arcgis_source='BAXTEL' with the same slug
    (via source_url), OR if a row from any source has the same name (case insensitive) within
    `dedupe_radius_miles` of the new coordinates.
    """
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    # Existing baxtel slugs by source_url
    cur.execute(
        "SELECT source_url FROM facilities WHERE source_url LIKE 'https://baxtel.com/data-center/%'"
    )
    existing_urls = {r[0] for r in cur.fetchall()}

    # All existing rows for proximity dedupe
    cur.execute("SELECT name, lat, lng FROM facilities WHERE state = 'VA'")
    existing = cur.fetchall()

    inserted = 0
    skipped = 0
    for fac in facilities:
        if fac.url in existing_urls:
            skipped += 1
            continue
        # Proximity + name dedupe
        is_dupe = False
        fac_name_lc = fac.name.lower().strip()
        for ename, elat, elng in existing:
            if elat is None or elng is None:
                continue
            if _haversine_miles(fac.lat, fac.lng, elat, elng) <= dedupe_radius_miles:
                if fac_name_lc == (ename or "").lower().strip():
                    is_dupe = True
                    break
        if is_dupe:
            skipped += 1
            continue

        county = _county_from_address_or_coords(fac.address, fac.lat, fac.lng)
        cur.execute(
            """
            INSERT INTO facilities (
                name, operator_id, county, state, lat, lng, address,
                year_online, source_url, arcgis_source, operational_status,
                is_inventory_only, last_enriched_at
            )
            VALUES (?, NULL, ?, 'VA', ?, ?, ?, ?, ?, 'BAXTEL', ?, 1, CURRENT_TIMESTAMP)
            """,
            (
                fac.name,
                county,
                fac.lat,
                fac.lng,
                fac.address,
                fac.year_built,
                fac.url,
                fac.status,
            ),
        )
        inserted += 1
        existing.append((fac.name, fac.lat, fac.lng))

    conn.commit()
    conn.close()
    return inserted, skipped


# Rough county lookup by VA region. Lat/lng-based heuristic — good enough for
# inventory rows that we'll enrich later.
_COUNTY_HEURISTICS = [
    # (lat_min, lat_max, lng_min, lng_max, county)
    (38.85, 39.30, -77.75, -77.30, "Loudoun"),      # Ashburn/Sterling/Leesburg
    (38.60, 38.95, -77.75, -77.30, "Fairfax"),      # Reston/Herndon/Chantilly
    (38.55, 38.90, -77.85, -77.30, "Prince William"),  # Manassas/Bristow/Gainesville
    (38.40, 38.65, -77.95, -77.30, "Stafford"),
    (38.25, 38.45, -77.65, -77.25, "Spotsylvania"),
    (38.85, 39.30, -78.30, -77.75, "Fauquier"),
    (38.40, 38.85, -78.30, -77.75, "Culpeper"),
    (38.00, 38.40, -77.90, -77.20, "Fredericksburg/King George"),
    (37.40, 37.70, -77.65, -77.20, "Richmond/Henrico"),
    (36.65, 37.10, -76.50, -75.85, "Virginia Beach/Norfolk"),
]


def _county_from_address_or_coords(address: str | None, lat: float, lng: float) -> str:
    if address:
        a = address.lower()
        # cheap address parse — most baxtel addresses are just "12345 Foo Pl"
        # so usually we'll fall through to coords
        for needle, county in (
            ("ashburn", "Loudoun"), ("sterling", "Loudoun"), ("leesburg", "Loudoun"),
            ("dulles", "Loudoun"),
            ("reston", "Fairfax"), ("herndon", "Fairfax"), ("chantilly", "Fairfax"),
            ("vienna", "Fairfax"), ("fairfax", "Fairfax"), ("mclean", "Fairfax"),
            ("manassas", "Prince William"), ("gainesville", "Prince William"),
            ("bristow", "Prince William"), ("haymarket", "Prince William"),
            ("warrenton", "Fauquier"), ("culpeper", "Culpeper"),
            ("richmond", "Richmond"), ("ashland", "Hanover"),
            ("virginia beach", "Virginia Beach"), ("norfolk", "Norfolk"),
            ("alexandria", "Alexandria"), ("arlington", "Arlington"),
        ):
            if needle in a:
                return county
    for la_min, la_max, ln_min, ln_max, county in _COUNTY_HEURISTICS:
        if la_min <= lat <= la_max and ln_min <= lng <= ln_max:
            return county
    return "Unknown"


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def run(*, db_path: Path = DB_PATH, all_urls: bool = False, urls_file: Path | None = None) -> dict:
    """Discover VA facilities on Baxtel and insert into the atlas DB.

    Modes (in priority order):
      - `urls_file`: read one /data-center/<slug> URL per line from file (fastest, scoped)
      - `all_urls=True`: scan every canonical URL globally (~10k, ~30 min)
      - default: VA-keyword candidates from sitemap (~500 pages, ~8 min)
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if urls_file is not None and Path(urls_file).exists():
        with open(urls_file, "r", encoding="utf-8") as f:
            targets = [ln.strip() for ln in f if ln.strip()]
        logger.info("loaded %d URLs from %s", len(targets), urls_file)
    else:
        with httpx.Client(headers={"User-Agent": USER_AGENT}) as client:
            sitemap = _fetch_sitemap(client)
        canonical = _extract_canonical_dc_urls(sitemap)
        logger.info("sitemap canonical /data-center/ slugs: %d", len(canonical))
        if all_urls:
            targets = canonical
        else:
            targets = _filter_va_candidates(canonical)
    logger.info("fetch targets: %d", len(targets))

    facilities = asyncio.run(fetch_all(targets))
    inserted, skipped = insert_facilities(facilities, db_path=db_path)
    logger.info("DB insert: inserted=%d skipped=%d", inserted, skipped)

    return {
        "candidates": len(targets),
        "va_confirmed": len(facilities),
        "inserted": inserted,
        "skipped": skipped,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--all", action="store_true",
        help="Scan every /data-center/ slug globally (slow, ~30 min) instead of only VA-keyword candidates.",
    )
    parser.add_argument(
        "--urls-file", type=str, default=None,
        help="Read /data-center/<slug> URLs from a file (one per line). Highest priority.",
    )
    args = parser.parse_args()

    result = run(
        all_urls=args.all,
        urls_file=Path(args.urls_file) if args.urls_file else None,
    )
    print(result)
