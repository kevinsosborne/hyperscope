"""News article ingest via Google News RSS.

Pattern A (facility-specific): exact-quoted facility name + "data center"
Pattern B (county-level):      "<county> county" + "data center" + virginia

Notes:
- Google News RSS is free and rate-friendly. We self-limit to ~2 req/sec.
- Returned <link> tags point at google.com/rss/articles/... which redirects to
  the source publisher. We attempt to resolve canonical URLs via a HEAD request
  but accept the google redirect URL as a fallback so the row still has a
  clickable destination. UNIQUE(url) prevents duplicates across runs.
- Top 20 articles per query. Idempotent — re-runs only insert new URLs.
"""
from __future__ import annotations

import logging
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html import unescape
from typing import Iterable
from urllib.parse import quote_plus, urlparse

import httpx

from services import cache

log = logging.getLogger("news_fetch")

GOOGLE_NEWS_BASE = "https://news.google.com/rss/search"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; HyperscopeBot/0.1; +https://hyperscope.local)"
}
RATE_DELAY_SEC = 0.5  # 2 req/sec
MAX_ARTICLES_PER_QUERY = 20
HTTP_TIMEOUT = 20.0


def _build_facility_query(facility_name: str) -> str:
    """Exact-quoted facility name + 'data center'."""
    return f'"{facility_name}" "data center"'


# Per-operator "press-friendly" name mappings — Google News uses publisher-style
# spellings, not internal DB codes like 'AVA8' / 'ACC11'. Falling back to the
# operator + the city/parent campus produces far more recall when the canonical
# DB name returns 0 hits.
_OPERATOR_PRESS_NAME = {
    "Amazon Web Services": "Amazon",
    "Amazon Web Services (AWS)": "Amazon",
    "Microsoft": "Microsoft",
    "Google": "Google",
    "Meta": "Meta",
    "Equinix": "Equinix",
    "Digital Realty": "Digital Realty",
    "QTS": "QTS",
    "CyrusOne": "CyrusOne",
    "Aligned Data Centers": "Aligned",
    "Compass Datacenters": "Compass",
    "Vantage Data Centers": "Vantage",
    "STACK Infrastructure": "STACK",
    "DataBank": "DataBank",
    "Iron Mountain": "Iron Mountain",
    "NTT": "NTT",
    "EdgeConneX": "EdgeConneX",
    "Sabey Data Centers": "Sabey",
    "CloudHQ": "CloudHQ",
    "Coresite": "Coresite",
    "Other": None,
}


def _build_facility_fallback_queries(facility: dict) -> list[str]:
    """When the exact-name query returns nothing, try operator+location combos."""
    out: list[str] = []
    op = facility.get("operator_name")
    campus = facility.get("parent_campus")
    county = facility.get("county")
    press_op = _OPERATOR_PRESS_NAME.get(op, op) if op else None
    # Operator + campus
    if press_op and campus:
        out.append(f'"{press_op}" "{campus}" "data center"')
    # Operator + county
    if press_op and county:
        out.append(f'"{press_op}" "{county}" "data center" virginia')
    return out


def _build_county_query(county: str) -> str:
    return f'"{county} county" "data center" virginia'


def _build_rss_url(query: str) -> str:
    return (
        f"{GOOGLE_NEWS_BASE}?q={quote_plus(query)}"
        f"&hl=en-US&gl=US&ceid=US:en"
    )


def _strip_html(text: str) -> str:
    """Strip HTML tags + entities from Google News description snippet."""
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _parse_rfc822_date(text: str | None) -> str | None:
    """Convert RFC-822 pubDate ('Wed, 14 May 2025 12:34:00 GMT') -> ISO date 'YYYY-MM-DD'."""
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text)
        return dt.date().isoformat()
    except (TypeError, ValueError, IndexError):
        return None


def _extract_source(item: ET.Element, ns: dict | None = None) -> str | None:
    """Google News RSS items put publisher in <source> tag."""
    src = item.find("source")
    if src is not None and src.text:
        return src.text.strip()
    return None


def _parse_rss(xml_text: str) -> list[dict]:
    """Parse Google News RSS XML and return list of {title, link, source, pubDate, snippet}."""
    out: list[dict] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        log.warning("XML parse error: %s", e)
        return out

    channel = root.find("channel")
    if channel is None:
        return out
    for item in channel.findall("item"):
        title_el = item.find("title")
        link_el = item.find("link")
        if title_el is None or link_el is None or not link_el.text:
            continue
        title = (title_el.text or "").strip()
        link = link_el.text.strip()
        pubdate_el = item.find("pubDate")
        desc_el = item.find("description")
        out.append({
            "title": title,
            "link": link,
            "source": _extract_source(item),
            "published_date": _parse_rfc822_date(pubdate_el.text if pubdate_el is not None else None),
            "snippet": _strip_html(desc_el.text if desc_el is not None else ""),
        })
    return out


def _resolve_canonical(client: httpx.Client, url: str) -> str:
    """Follow redirects from a Google News URL to its publisher canonical.

    Google News links are 302-redirect proxies. We HEAD-follow once; if HEAD is
    refused (some publishers block it) we fall back to GET. On any failure we
    return the original google.com URL so the row still has a working link.
    """
    try:
        r = client.head(url, follow_redirects=True, timeout=HTTP_TIMEOUT)
        if r.status_code < 400 and r.url and "news.google.com" not in str(r.url):
            return str(r.url)
    except httpx.HTTPError:
        pass
    try:
        r = client.get(url, follow_redirects=True, timeout=HTTP_TIMEOUT)
        if r.status_code < 400 and r.url and "news.google.com" not in str(r.url):
            return str(r.url)
    except httpx.HTTPError:
        pass
    return url


def _fetch_rss(client: httpx.Client, rss_url: str) -> list[dict]:
    try:
        r = client.get(rss_url, headers=DEFAULT_HEADERS, timeout=HTTP_TIMEOUT)
    except httpx.HTTPError as e:
        log.warning("RSS fetch failed for %s: %s", rss_url, e)
        return []
    if r.status_code != 200:
        log.warning("RSS non-200 for %s: %s", rss_url, r.status_code)
        return []
    return _parse_rss(r.text)


def _insert_article(
    *,
    facility_id: int | None,
    county: str | None,
    title: str,
    source: str | None,
    url: str,
    published_date: str | None,
    snippet: str | None,
) -> bool:
    """Insert one article. Returns True if a new row was inserted, False on UNIQUE conflict."""
    with cache.get_conn() as conn:
        try:
            conn.execute(
                """INSERT INTO news_articles
                       (facility_id, county, title, source, url, published_date, snippet)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (facility_id, county, title, source, url, published_date, snippet),
            )
            return True
        except Exception as e:  # noqa: BLE001
            # UNIQUE constraint on url; harmless on idempotent reruns.
            msg = str(e)
            if "UNIQUE" in msg or "unique" in msg:
                return False
            log.warning("Insert failed for %s: %s", url, e)
            return False


def _domain_from_url(url: str) -> str | None:
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:  # noqa: BLE001
        return None


def fetch_news_for_query(
    *,
    query: str,
    facility_id: int | None = None,
    county: str | None = None,
    max_articles: int = MAX_ARTICLES_PER_QUERY,
    resolve_urls: bool = False,
    client: httpx.Client | None = None,
) -> int:
    """Pull Google News RSS for one query, insert up to N rows. Returns rows inserted."""
    own_client = client is None
    if own_client:
        client = httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=False)
    try:
        rss_url = _build_rss_url(query)
        items = _fetch_rss(client, rss_url)
        log.info("query=%r returned %d items", query, len(items))
        inserted = 0
        for item in items[:max_articles]:
            url = item["link"]
            if resolve_urls:
                # Resolve only if it's a Google News proxy URL
                if "news.google.com" in url:
                    canonical = _resolve_canonical(client, url)
                    if canonical:
                        url = canonical
                    # gentle pacing on URL resolution too
                    time.sleep(RATE_DELAY_SEC)
            # Prefer publisher host as `source` if we don't have one from RSS.
            source = item.get("source") or _domain_from_url(url)
            ok = _insert_article(
                facility_id=facility_id,
                county=county,
                title=item["title"],
                source=source,
                url=url,
                published_date=item.get("published_date"),
                snippet=item.get("snippet"),
            )
            if ok:
                inserted += 1
        time.sleep(RATE_DELAY_SEC)
        return inserted
    finally:
        if own_client:
            client.close()


def run_for_facilities(facility_ids: Iterable[int], *, resolve_urls: bool = False) -> dict[int, int]:
    """Run facility-specific RSS query for each facility. Returns {facility_id: rows_inserted}.

    Strategy: try the exact-quoted facility name first. If that returns zero
    items (very common — internal DB names like 'AVA8' or 'ACC11' don't appear
    in press coverage), fall back to operator + parent_campus and operator +
    county combos. The facility_id is still attached on every insert so the
    /facility/{id}/news endpoint gets the best available recall.
    """
    fac_id_list = list(facility_ids)
    results: dict[int, int] = {}
    with cache.get_conn() as conn:
        rows = conn.execute(
            f"""SELECT f.id, f.name, f.county, f.parent_campus,
                       o.name AS operator_name
                FROM facilities f
                LEFT JOIN operators o ON o.id = f.operator_id
                WHERE f.id IN ({','.join('?' * len(fac_id_list))})""",
            tuple(fac_id_list),
        ).fetchall()
    facilities = [dict(r) for r in rows]
    with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=False) as client:
        for f in facilities:
            primary = _build_facility_query(f["name"])
            inserted = fetch_news_for_query(
                query=primary,
                facility_id=f["id"],
                county=f.get("county"),
                resolve_urls=resolve_urls,
                client=client,
            )
            if inserted == 0:
                # Try fallback queries — operator + campus, operator + county.
                for fq in _build_facility_fallback_queries(f):
                    add = fetch_news_for_query(
                        query=fq,
                        facility_id=f["id"],
                        county=f.get("county"),
                        resolve_urls=resolve_urls,
                        client=client,
                    )
                    inserted += add
                    if inserted >= MAX_ARTICLES_PER_QUERY:
                        break
            results[f["id"]] = inserted
            log.info("facility %s (%s) -> %d new", f["id"], f["name"], inserted)
    return results


def run_for_counties(counties: Iterable[str], *, resolve_urls: bool = False) -> dict[str, int]:
    """Run county-level RSS query for each county. Returns {county_name: rows_inserted}."""
    results: dict[str, int] = {}
    with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=False) as client:
        for county in counties:
            q = _build_county_query(county)
            inserted = fetch_news_for_query(
                query=q,
                facility_id=None,
                county=county,
                resolve_urls=resolve_urls,
                client=client,
            )
            results[county] = inserted
            log.info("county %s -> %d new", county, inserted)
    return results


def list_articles_for_facility(facility_id: int, limit: int = 25) -> list[dict]:
    """Articles directly tied to a facility_id, ordered newest first."""
    with cache.get_conn() as conn:
        rows = conn.execute(
            """SELECT id, facility_id, county, title, source, url, published_date,
                      snippet, fetched_at
               FROM news_articles
               WHERE facility_id = ?
               ORDER BY (published_date IS NULL), published_date DESC, fetched_at DESC
               LIMIT ?""",
            (facility_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def list_articles_for_county(county: str, limit: int = 25) -> list[dict]:
    """All articles tagged to a county (facility-specific + county-level), newest first."""
    with cache.get_conn() as conn:
        rows = conn.execute(
            """SELECT id, facility_id, county, title, source, url, published_date,
                      snippet, fetched_at
               FROM news_articles
               WHERE county = ?
               ORDER BY (published_date IS NULL), published_date DESC, fetched_at DESC
               LIMIT ?""",
            (county, limit),
        ).fetchall()
        return [dict(r) for r in rows]


# ---------- CLI entry ----------
def _resolve_county_name_by_slug(slug: str) -> str | None:
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parent.parent / "data" / "county_data.json"
    with open(path, "r", encoding="utf-8") as f:
        data = __import__("json").load(f)
    for name, info in data["counties"].items():
        if info["slug"] == slug.lower():
            return name
    return None


def main():
    """CLI entry: pulls news for top-30 scored facilities (excluding facility 80) +
    all 20 counties in county_data.json. Prints per-target counts and totals."""
    import argparse
    import json as _json
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Fetch Google News RSS into atlas.sqlite")
    parser.add_argument("--top-n", type=int, default=30,
                        help="Top N facilities by mw_est to ingest (default 30)")
    parser.add_argument("--skip-id", type=int, default=80,
                        help="Facility id to skip (default 80, catch-all)")
    parser.add_argument("--resolve", action="store_true",
                        help="Attempt to follow Google News redirects to publisher canonical URLs "
                             "(slower; Google often blocks, so disabled by default).")
    parser.add_argument("--counties-only", action="store_true",
                        help="Only run the 20-county queries, skip facility queries")
    parser.add_argument("--facilities-only", action="store_true",
                        help="Only run facility queries, skip county queries")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # Resolve target facilities
    with cache.get_conn() as conn:
        rows = conn.execute(
            """SELECT f.id FROM facilities f
               JOIN facility_scores s ON s.facility_id = f.id
               WHERE f.id != ?
               ORDER BY f.mw_est DESC NULLS LAST, f.id
               LIMIT ?""",
            (args.skip_id, args.top_n),
        ).fetchall()
        facility_ids = [r["id"] for r in rows]

    # Resolve target counties
    path = Path(__file__).resolve().parent.parent / "data" / "county_data.json"
    with open(path, "r", encoding="utf-8") as f:
        data = _json.load(f)
    county_names = list(data["counties"].keys())

    log.info("Target: %d facilities + %d counties", len(facility_ids), len(county_names))

    fac_results: dict[int, int] = {}
    cnty_results: dict[str, int] = {}

    if not args.counties_only:
        fac_results = run_for_facilities(facility_ids, resolve_urls=args.resolve)
    if not args.facilities_only:
        cnty_results = run_for_counties(county_names, resolve_urls=args.resolve)

    # Totals
    with cache.get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) AS n FROM news_articles").fetchone()["n"]
    print("\n=== SUMMARY ===")
    print(f"Total articles in news_articles: {total}")
    print(f"Facilities queried: {len(fac_results)}")
    print(f"Counties queried: {len(cnty_results)}")
    if fac_results:
        sorted_f = sorted(fac_results.items(), key=lambda kv: -kv[1])
        print("\nTop 10 facilities by new articles inserted this run:")
        with cache.get_conn() as conn:
            for fid, n in sorted_f[:10]:
                name = conn.execute("SELECT name FROM facilities WHERE id = ?", (fid,)).fetchone()
                print(f"  facility_id={fid:>4}  +{n:>3}  {name['name'] if name else '?'}")
    if cnty_results:
        sorted_c = sorted(cnty_results.items(), key=lambda kv: -kv[1])
        print("\nTop 10 counties by new articles inserted this run:")
        for cn, n in sorted_c[:10]:
            print(f"  {cn:<20}  +{n}")


if __name__ == "__main__":
    main()
