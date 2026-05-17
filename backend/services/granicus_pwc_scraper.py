"""Prince William County public-record scraper.

Probes both Civicweb + Granicus subdomains for PWC and falls back to direct
fetch of the PWC Digital Gateway CPA page on pwcva.gov. Filters for
data-center / PW Digital Gateway / CPA / DCOZO / zoning / Manassas Battlefield
content and downloads the top 15 most-relevant PDFs.

Outputs:
    backend/data/cache/granicus_pwc/{slug}.pdf
    backend/data/cache/granicus_pwc/index.json

Usage:
    python -m services.granicus_pwc_scraper [--limit 15]
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote

import requests

log = logging.getLogger("granicus_pwc_scraper")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache" / "granicus_pwc"
INDEX_PATH = CACHE_DIR / "index.json"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# Granicus / Civicweb subdomains observed across VA jurisdictions. We probe
# all candidates and use whichever responds 200.
PWC_GRANICUS_CANDIDATES = [
    "https://pwcva.granicus.com/ViewPublisher.php?view_id=1",
    "https://pwcva.granicus.com/ViewPublisher.php?view_id=2",
    "https://pwcountyva.granicus.com/ViewPublisher.php?view_id=1",
    "https://pwc.granicus.com/ViewPublisher.php?view_id=1",
    "https://princewilliamcounty.civicweb.net/Portal/MeetingTypeList.aspx",
    "https://pwcountyva.civicweb.net/Portal/MeetingTypeList.aspx",
]

# Hub page on the county site that aggregates Digital Gateway CPA docs.
PWCVA_HUB_PAGES = [
    "https://www.pwcva.gov/department/planning-office/pw-digital-gateway",
    "https://www.pwcva.gov/department/planning-office",
]

# Topic filter: any of these substrings (case-insensitive) in the filename or
# anchor text marks the doc as relevant.
RELEVANT_TERMS = [
    "data center", "data-center", "digital gateway", "pwdigitalgateway",
    "cpa2021-00004", "cpa", "dcozo", "comprehensive plan", "zoning",
    "rez2022", "proffer", "battlefield", "manassas", "rezoning",
    "occoquan", "viewshed", "groundwater", "watershed", "overlay",
    "special use permit", "sup", "bocs", "planning commission", "pc ",
    "staff report", "resolution",
]

# Strongly preferred document types (boost priority): staff reports, BOS
# resolutions, proffer packets, applicant responses, planning commission
# memos.
PRIORITY_TERMS = [
    ("res._no._", 5), ("res22-", 5), ("res21-", 5), ("res-22-", 5),
    ("proffer", 4), ("staff", 4), ("staff report", 4),
    ("digital gateway", 4), ("cpa2021-00004", 4),
    ("rez2022", 4), ("bocs", 3), ("planning commission", 3),
    ("pc worksession", 3), ("memo to pc", 3), ("memo", 2),
    ("viewshed", 2), ("groundwater", 2), ("overlay", 2),
    ("occoquan", 2), ("battlefield", 3),
    ("frequently asked questions", 1), ("faq", 1),
    ("applicant response", 2), ("draft plan", 2),
    ("comment", 1), ("hearing", 2),
]


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })
    # Warm-up: fetch pwcva.gov root so we get any cookies + bypass naive bot blocks.
    try:
        s.get("https://www.pwcva.gov/", timeout=20)
    except Exception:
        pass
    return s


def probe_granicus(session: requests.Session) -> str | None:
    """Try each Granicus/Civicweb candidate; return first that returns 200."""
    for url in PWC_GRANICUS_CANDIDATES:
        try:
            r = session.get(url, timeout=15, allow_redirects=True)
            if r.status_code == 200 and len(r.text) > 500:
                log.info("Granicus/Civicweb HIT: %s", url)
                return url
            log.info("  %d %s", r.status_code, url)
        except Exception as e:
            log.info("  ERR %s: %s", url, str(e)[:80])
    log.info("No Granicus/Civicweb endpoint responding. Falling back to PWCVA.gov.")
    return None


def collect_pdf_links(session: requests.Session, page_url: str) -> list[dict]:
    """Fetch page_url, extract all PDF links + nearby anchor text.

    Returns list of {url, filename, anchor_text}.
    """
    try:
        r = session.get(page_url, timeout=25, allow_redirects=True)
        if r.status_code != 200:
            log.warning("  %d on %s", r.status_code, page_url)
            return []
    except Exception as e:
        log.warning("  fetch failed %s: %s", page_url, str(e)[:80])
        return []

    html = r.text
    base = r.url

    # Match <a href="...something.pdf...">anchor text</a> -- liberal regex,
    # captures the href and the anchor text up to 200 chars.
    pattern = re.compile(
        r"""<a\s+[^>]*?href=['"]([^'"]*?\.pdf[^'"]*)['"][^>]*?>(.{0,400}?)</a>""",
        re.IGNORECASE | re.DOTALL,
    )
    results = []
    seen = set()
    for href, anchor in pattern.findall(html):
        full = urljoin(base, href)
        if full in seen:
            continue
        seen.add(full)
        # Strip HTML tags out of anchor text
        anchor_clean = re.sub(r"<[^>]+>", " ", anchor)
        anchor_clean = re.sub(r"\s+", " ", anchor_clean).strip()[:200]
        filename = unquote(urlparse(full).path.split("/")[-1])
        results.append({
            "url": full,
            "filename": filename,
            "anchor_text": anchor_clean,
        })
    return results


def score_relevance(item: dict) -> int:
    """Score a PDF link by topic priority + filename keywords. Higher = better."""
    haystack = (item.get("filename", "") + " " + item.get("anchor_text", "")).lower()
    if not any(term in haystack for term in RELEVANT_TERMS):
        return 0
    score = 1
    for term, weight in PRIORITY_TERMS:
        if term in haystack:
            score += weight
    return score


def download(session: requests.Session, url: str, out_path: Path) -> bool:
    if out_path.exists() and out_path.stat().st_size > 1024:
        log.info("    cached: %s", out_path.name)
        return True
    try:
        r = session.get(url, timeout=60, allow_redirects=True, stream=True)
        if r.status_code != 200:
            log.warning("    %d on %s", r.status_code, url)
            return False
        # Make sure it's actually a PDF (Content-Type or magic bytes)
        ct = r.headers.get("Content-Type", "").lower()
        with open(out_path, "wb") as f:
            chunk_count = 0
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
                    chunk_count += 1
        size = out_path.stat().st_size
        if size < 1024:
            log.warning("    too small (%d B); deleting", size)
            out_path.unlink(missing_ok=True)
            return False
        # Magic-byte sanity check
        with open(out_path, "rb") as f:
            head = f.read(8)
        if not head.startswith(b"%PDF"):
            log.warning("    not a PDF (head=%r); deleting", head[:8])
            out_path.unlink(missing_ok=True)
            return False
        log.info("    OK %d KB %s", size // 1024, out_path.name)
        return True
    except Exception as e:
        log.warning("    download failed: %s", str(e)[:100])
        return False


def slugify(filename: str) -> str:
    name = filename.rsplit(".pdf", 1)[0]
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    return name.strip("._-")[:120] + ".pdf"


def run(limit: int = 15) -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    session = _session()

    granicus_url = probe_granicus(session)
    all_links: list[dict] = []

    # 1. If a Granicus/Civicweb endpoint responded, scrape it first.
    if granicus_url:
        log.info("Scraping Granicus/Civicweb listing: %s", granicus_url)
        all_links.extend(collect_pdf_links(session, granicus_url))

    # 2. Always scrape PWCVA.gov hub pages for the actual document set.
    for hub in PWCVA_HUB_PAGES:
        log.info("Scraping PWCVA.gov hub: %s", hub)
        items = collect_pdf_links(session, hub)
        log.info("  found %d PDF links", len(items))
        all_links.extend(items)

    # Dedupe by URL
    by_url: dict[str, dict] = {}
    for item in all_links:
        if item["url"] not in by_url:
            by_url[item["url"]] = item

    # Score + sort
    scored = []
    for item in by_url.values():
        score = score_relevance(item)
        if score > 0:
            item["score"] = score
            scored.append(item)
    scored.sort(key=lambda x: (-x["score"], x["filename"]))

    log.info("Found %d relevant PDFs (of %d total)", len(scored), len(by_url))
    log.info("Top 5 by score:")
    for item in scored[:5]:
        log.info("  [%d] %s", item["score"], item["filename"][:80])

    # Download top N. If a doc 403s (e.g. eservice.pwcgov.org Cloudfront block),
    # advance into the long tail until we hit `limit` successes.
    downloaded = []
    for item in scored:
        if len(downloaded) >= limit:
            break
        slug = slugify(item["filename"])
        out_path = CACHE_DIR / slug
        log.info("  downloading [%d] %s", item["score"], item["filename"][:80])
        ok = download(session, item["url"], out_path)
        if ok:
            downloaded.append({
                **item,
                "local_path": str(out_path.relative_to(CACHE_DIR.parent.parent.parent)),
                "slug": slug,
                "downloaded_at": int(time.time()),
                "size_bytes": out_path.stat().st_size,
            })
        # Be polite
        time.sleep(0.5)

    # Save index
    index = {
        "source_pages": PWCVA_HUB_PAGES + ([granicus_url] if granicus_url else []),
        "granicus_endpoint": granicus_url,
        "total_links_seen": len(by_url),
        "relevant_count": len(scored),
        "downloaded_count": len(downloaded),
        "downloaded_at": int(time.time()),
        "documents": downloaded,
    }
    INDEX_PATH.write_text(json.dumps(index, indent=2), encoding="utf-8")
    log.info("Wrote index: %s (%d documents)", INDEX_PATH, len(downloaded))
    return index


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=15)
    args = ap.parse_args()
    result = run(limit=args.limit)
    print(f"\nDone. Downloaded {result['downloaded_count']} PDFs to {CACHE_DIR}")
