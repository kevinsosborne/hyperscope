"""Match Gemini deep_research citations (county-level news/articles) to specific facilities.

Pipeline:
  1. Load `data/county_data.json` and iterate `counties.*.deep_research.citations[]`.
  2. For each citation, fetch the page (follow redirects), strip HTML, take first 5KB.
  3. Classify via Gemini 2.5 Flash:
       - facility_names: array of VA data center facility names mentioned
       - operators_mentioned: array of operator names
       - county: VA county discussed
       - article_type: news | regulatory | court_filing | opinion | press_release
       - date_mentioned: YYYY-MM-DD if found, else null
       - sentiment: -1..+1
       - one_sentence_summary: <=25 words
  4. For each classified facility_name, fuzzy-match against `facilities` table by
     case-insensitive name-contains; if matched, insert into `news_articles`.
  5. Dedupe by URL, cache classifier responses per URL to
     `data/cache/citation_matcher/{md5}.json`.

Run:
  cd backend
  .venv/Scripts/python.exe -m services.citation_matcher
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from dotenv import load_dotenv

# Load env BEFORE importing llm_clients so the GCP/Gemini key checks pass
load_dotenv()

# Add backend root to sys.path so we can import pipelines.llm_clients when run as script
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from pipelines.llm_clients import gemini_complete  # noqa: E402

log = logging.getLogger("citation_matcher")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

COUNTY_DATA_PATH = BACKEND_ROOT / "data" / "county_data.json"
CACHE_DIR = BACKEND_ROOT / "data" / "cache" / "citation_matcher"
UNMATCHED_PATH = BACKEND_ROOT / "data" / "unmatched_citations.json"
SQLITE_PATH = BACKEND_ROOT / "data" / "atlas.sqlite"

USER_AGENT = "Mozilla/5.0 Hyperscope/1.0"
FETCH_TIMEOUT = 10
BODY_CHARS = 5000  # first 5KB of stripped body text
GEMINI_MODEL = "gemini-2.5-flash"
MAX_RETRIES = 2

NEWS_ARTICLES_DDL = """
CREATE TABLE IF NOT EXISTS news_articles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  facility_id INTEGER REFERENCES facilities(id),
  county TEXT,
  title TEXT NOT NULL,
  source TEXT,
  url TEXT NOT NULL UNIQUE,
  published_date TEXT,
  snippet TEXT,
  fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_news_articles_facility ON news_articles(facility_id);
CREATE INDEX IF NOT EXISTS idx_news_articles_county ON news_articles(county);
"""


CLASSIFIER_SYS = (
    "You analyze news/regulatory/legal articles about Virginia data centers. "
    "Return STRICT JSON only -- no markdown fences, no commentary."
)


CLASSIFIER_PROMPT_TEMPLATE = """Given a news article snippet + URL, identify:
- facility_names: array of strings. SPECIFIC Virginia data center facility/campus names mentioned (e.g. "AWS US-East-1 (Ashburn)", "PW Digital Gateway", "Microsoft Boydton", "Meta Henrico Campus", "Belmont Innovation Campus"). Only list facilities you can identify by name from the article snippet, NOT generic phrases like "a data center" or "the project". Empty array if none.
- operators_mentioned: array of operator names (Amazon, AWS, Microsoft, Google, Meta, Facebook, Equinix, Digital Realty, QTS, CyrusOne, Aligned, Compass, Vantage, STACK, DataBank, Iron Mountain, NTT, EdgeConneX, Sabey, CloudHQ, Coresite, etc.).
- county: single VA county name discussed (e.g. "Loudoun", "Prince William", "Fairfax", "Henrico", "Mecklenburg", "Spotsylvania", "Fauquier", "Caroline", "Stafford", "Albemarle", "Frederick", "Greene", "Goochland", "Hanover", "Powhatan", "Charles City", "King George", "Culpeper", "Orange", "Madison"). Empty string if not specific.
- article_type: one of "news", "regulatory", "court_filing", "opinion", "press_release".
- date_mentioned: YYYY-MM-DD if a publication or event date is clearly stated, else null.
- sentiment: float between -1.0 (strongly negative re: data centers) and +1.0 (strongly positive).
- one_sentence_summary: <= 25 words summarizing the article.

URL: {url}
Title hint: {title_hint}

Article snippet:
{snippet}

Return only the JSON object, no other text."""


# ---------- httpx fetch ----------

def fetch_page(url: str) -> tuple[int, str, str]:
    """Fetch a URL and return (status_code, final_url, body_text_stripped).

    Raises on network errors (caller handles).
    """
    with httpx.Client(
        follow_redirects=True,
        timeout=FETCH_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        r = client.get(url)
        final_url = str(r.url)
        text = ""
        if r.status_code == 200 and r.text:
            # Strip HTML -> text
            try:
                soup = BeautifulSoup(r.text, "lxml")
                # Remove script/style/nav
                for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "aside"]):
                    tag.decompose()
                title_tag = soup.find("title")
                page_title = title_tag.get_text(strip=True) if title_tag else ""
                body_text = soup.get_text(separator=" ", strip=True)
                # Collapse whitespace
                body_text = re.sub(r"\s+", " ", body_text)
                # Prepend the title so the classifier sees it explicitly
                text = (page_title + ". " + body_text) if page_title else body_text
                text = text[:BODY_CHARS]
            except Exception as e:
                log.debug("HTML parse error on %s: %s", final_url, e)
                # Fall back to raw text (truncated, with crude tag strip)
                text = re.sub(r"<[^>]+>", " ", r.text)[:BODY_CHARS]
        return r.status_code, final_url, text


# ---------- cache ----------

def _cache_path(url: str) -> Path:
    h = hashlib.md5(url.encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{h}.json"


def cache_get(url: str) -> dict | None:
    p = _cache_path(url)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def cache_put(url: str, payload: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _cache_path(url).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------- Gemini classifier ----------

def classify_article(url: str, title_hint: str, snippet: str) -> dict:
    """Call Gemini 2.5 Flash classifier. Returns parsed JSON dict."""
    prompt = CLASSIFIER_PROMPT_TEMPLATE.format(
        url=url,
        title_hint=title_hint or "",
        snippet=snippet or "(empty)",
    )
    for attempt in range(MAX_RETRIES + 1):
        try:
            raw = gemini_complete(
                model=GEMINI_MODEL,
                prompt=prompt,
                system=CLASSIFIER_SYS,
                response_json=True,
                max_tokens=1024,
            )
            raw = (raw or "").strip()
            # Strip ```json fences if model returned them despite mime type
            if raw.startswith("```"):
                raw = re.sub(r"^```(?:json)?\s*", "", raw)
                raw = re.sub(r"\s*```$", "", raw)
            data = json.loads(raw)
            # Normalize shapes
            data["facility_names"] = data.get("facility_names") or []
            data["operators_mentioned"] = data.get("operators_mentioned") or []
            data["county"] = data.get("county") or ""
            data["article_type"] = data.get("article_type") or "news"
            data["date_mentioned"] = data.get("date_mentioned") or None
            try:
                data["sentiment"] = float(data.get("sentiment") or 0.0)
            except Exception:
                data["sentiment"] = 0.0
            data["one_sentence_summary"] = data.get("one_sentence_summary") or ""
            return data
        except json.JSONDecodeError as e:
            log.warning("Classifier returned non-JSON (attempt %d): %s", attempt + 1, str(e)[:100])
            if attempt == MAX_RETRIES:
                raise
        except Exception as e:
            log.warning("Classifier error (attempt %d): %s", attempt + 1, str(e)[:200])
            if attempt == MAX_RETRIES:
                raise
            time.sleep(1.5)
    raise RuntimeError("classify_article unreachable")


# ---------- facility matching ----------

def load_facilities() -> list[dict]:
    """Load all facilities w/ operator name for fuzzy matching."""
    with sqlite3.connect(SQLITE_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT f.id, f.name, f.county, o.name AS operator_name
            FROM facilities f
            LEFT JOIN operators o ON o.id = f.operator_id
        """).fetchall()
        return [dict(r) for r in rows]


def _normalize(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower())


# Common name expansion: Gemini-extracted facility names rarely match our DB names exactly.
# Map short phrases to "must include this token" hints.
_ALIASES = {
    "facebook": "meta",
    "meta": "meta",
    "amazon": "aws",
    "amazon web services": "aws",
}


def _score_facility(facility_name: str, county_hint: str, f: dict) -> int:
    """Compute match score between an extracted facility_name + county and a DB facility."""
    norm_q = _normalize(facility_name)
    if not norm_q.strip():
        return 0
    q_tokens = [t for t in norm_q.split() if len(t) >= 3]
    if not q_tokens:
        return 0
    q_tokens = [_ALIASES.get(t, t) for t in q_tokens]
    q_set = set(q_tokens)
    county_norm = _normalize(county_hint)

    name_norm = _normalize(f["name"])
    op_norm = _normalize(f.get("operator_name") or "")
    combined = name_norm + " " + op_norm
    score = 0
    for t in q_set:
        if t in combined:
            score += 2
            if len(t) >= 4:
                score += 1
    if county_norm:
        fc_norm = _normalize(f["county"])
        if county_norm in fc_norm or fc_norm in county_norm:
            score += 2
        else:
            # Penalize cross-county so a "Loudoun" facility doesn't outscore
            # a Prince William one for a Prince William article.
            score -= 1
    return score


def match_facility(facility_name: str, county_hint: str, all_facilities: list[dict]) -> dict | None:
    """Best-effort fuzzy match facility_name -> single facilities row, or None."""
    best = None
    best_score = 0
    for f in all_facilities:
        s = _score_facility(facility_name, county_hint, f)
        if s > best_score:
            best_score = s
            best = f
    if best and best_score >= 4:
        return best
    return None


def best_facility_for_article(facility_names: list[str], county_hint: str,
                              all_facilities: list[dict]) -> tuple[dict | None, str | None, int]:
    """Pick the single best facility across all classifier-extracted facility names.

    Returns (facility_row | None, matched_extracted_name | None, score).
    """
    best_f = None
    best_score = 0
    best_name: str | None = None
    for fname in facility_names or []:
        for f in all_facilities:
            s = _score_facility(fname, county_hint, f)
            if s > best_score:
                best_score = s
                best_f = f
                best_name = fname
    if best_f and best_score >= 4:
        return best_f, best_name, best_score
    return None, None, 0


# ---------- DB helpers ----------

@contextmanager
def get_conn():
    conn = sqlite3.connect(SQLITE_PATH, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


def ensure_news_articles_table() -> None:
    with get_conn() as conn:
        conn.executescript(NEWS_ARTICLES_DDL)


def upsert_news_article(
    *,
    facility_id: int | None,
    county: str | None,
    title: str,
    source: str | None,
    url: str,
    published_date: str | None,
    snippet: str | None,
) -> int | None:
    """Insert or update by URL (UNIQUE). Returns row id."""
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM news_articles WHERE url = ?", (url,)).fetchone()
        if existing:
            # Update facility_id if we now have one and it was previously null
            conn.execute(
                """UPDATE news_articles SET
                       facility_id = COALESCE(?, facility_id),
                       county = COALESCE(?, county),
                       title = COALESCE(?, title),
                       source = COALESCE(?, source),
                       published_date = COALESCE(?, published_date),
                       snippet = COALESCE(?, snippet)
                   WHERE url = ?""",
                (facility_id, county, title, source, published_date, snippet, url),
            )
            return existing["id"]
        cur = conn.execute(
            """INSERT INTO news_articles
                   (facility_id, county, title, source, url, published_date, snippet)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (facility_id, county, title, source, url, published_date, snippet),
        )
        return cur.lastrowid


# ---------- main orchestration ----------

def _source_from_url(url: str, title: str) -> str:
    """Derive a 'source' label from URL host."""
    try:
        host = urlparse(url).hostname or ""
        host = host.removeprefix("www.")
        return host or (title or "")
    except Exception:
        return title or url


def run() -> dict:
    load_dotenv()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ensure_news_articles_table()

    with open(COUNTY_DATA_PATH, "r", encoding="utf-8") as f:
        county_data = json.load(f)

    facilities = load_facilities()
    log.info("Loaded %d facilities for matching", len(facilities))

    # Collect all citations, dedupe by URL
    seen_urls: set[str] = set()
    queue: list[dict] = []  # {county, title, url}
    for county_name, info in county_data["counties"].items():
        dr = info.get("deep_research") or {}
        for c in dr.get("citations") or []:
            url = (c.get("uri") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            queue.append({
                "county": county_name,
                "title": c.get("title") or "",
                "url": url,
            })

    log.info("Total unique citations: %d", len(queue))

    stats = {
        "citations_total": len(queue),
        "fetched_ok": 0,
        "fetch_failed": 0,
        "classified": 0,
        "classifier_failed": 0,
        "from_cache": 0,
        "links_created": 0,
        "articles_inserted": 0,
        "unmatched_articles": 0,
    }

    unmatched: list[dict] = []
    facility_link_counts: dict[int, int] = {}
    matched_samples: list[dict] = []

    for i, cite in enumerate(queue):
        url = cite["url"]
        county_label = cite["county"]
        title_hint = cite["title"]

        log.info("[%d/%d] %s :: %s", i + 1, len(queue), county_label, title_hint or url[:80])

        cached = cache_get(url)
        snippet_for_db: str | None = None
        final_url = url
        classification: dict | None = None
        status_code: int | None = None
        fetch_error: str | None = None

        if cached:
            classification = cached.get("classification")
            snippet_for_db = cached.get("snippet")
            final_url = cached.get("final_url") or url
            status_code = cached.get("status_code")
            stats["from_cache"] += 1
        else:
            try:
                status_code, final_url, body_text = fetch_page(url)
            except Exception as e:
                fetch_error = str(e)[:200]
                stats["fetch_failed"] += 1
                log.warning("  fetch err: %s", fetch_error)
                payload = {
                    "url": url,
                    "final_url": url,
                    "status_code": None,
                    "snippet": None,
                    "fetch_error": fetch_error,
                    "classification": None,
                }
                cache_put(url, payload)
                unmatched.append({
                    "county": county_label,
                    "title": title_hint,
                    "url": url,
                    "final_url": url,
                    "reason": f"fetch_error: {fetch_error}",
                })
                continue

            if status_code != 200 or not body_text:
                stats["fetch_failed"] += 1
                log.warning("  HTTP %s on %s", status_code, final_url[:100])
                payload = {
                    "url": url,
                    "final_url": final_url,
                    "status_code": status_code,
                    "snippet": None,
                    "fetch_error": f"HTTP {status_code}",
                    "classification": None,
                }
                cache_put(url, payload)
                unmatched.append({
                    "county": county_label,
                    "title": title_hint,
                    "url": url,
                    "final_url": final_url,
                    "reason": f"HTTP {status_code}",
                })
                continue
            stats["fetched_ok"] += 1
            snippet_for_db = body_text

            try:
                classification = classify_article(final_url, title_hint, body_text)
                stats["classified"] += 1
            except Exception as e:
                stats["classifier_failed"] += 1
                log.warning("  classifier err: %s", str(e)[:200])
                payload = {
                    "url": url,
                    "final_url": final_url,
                    "status_code": status_code,
                    "snippet": body_text[:500],
                    "fetch_error": None,
                    "classification": None,
                    "classifier_error": str(e)[:500],
                }
                cache_put(url, payload)
                unmatched.append({
                    "county": county_label,
                    "title": title_hint,
                    "url": url,
                    "final_url": final_url,
                    "reason": f"classifier_error: {str(e)[:120]}",
                })
                continue

            payload = {
                "url": url,
                "final_url": final_url,
                "status_code": status_code,
                "snippet": body_text[:500],
                "fetch_error": None,
                "classification": classification,
            }
            cache_put(url, payload)

        # If we got here w/o classification (and we're using cached entry that was an error)
        if not classification:
            unmatched.append({
                "county": county_label,
                "title": title_hint,
                "url": url,
                "final_url": final_url,
                "reason": cached.get("fetch_error") or cached.get("classifier_error") or "no_classification" if cached else "no_classification",
            })
            continue

        # Article display title: prefer title_hint, else fall back to summary, else host
        display_title = (title_hint or classification.get("one_sentence_summary") or _source_from_url(final_url, title_hint))[:300]
        source = _source_from_url(final_url, display_title)
        published_date = classification.get("date_mentioned")
        summary = classification.get("one_sentence_summary") or ""
        # Use the summary as snippet for DB (compact, classifier-derived)
        db_snippet = summary if summary else (snippet_for_db[:500] if snippet_for_db else None)

        facility_names = classification.get("facility_names") or []
        county_from_article = classification.get("county") or county_label

        # Pick the SINGLE best facility for this article. URL is UNIQUE in the table
        # so each article gets exactly one primary facility_id.
        best, matched_extracted_name, match_score = best_facility_for_article(
            facility_names, county_from_article, facilities,
        )

        if best:
            article_id = upsert_news_article(
                facility_id=best["id"],
                county=best["county"] or county_from_article,
                title=display_title,
                source=source,
                url=final_url,
                published_date=published_date,
                snippet=db_snippet,
            )
            stats["links_created"] += 1
            stats["articles_inserted"] += 1
            facility_link_counts[best["id"]] = facility_link_counts.get(best["id"], 0) + 1
            if len(matched_samples) < 5:
                matched_samples.append({
                    "article_id": article_id,
                    "facility_id": best["id"],
                    "facility_name": best["name"],
                    "facility_county": best["county"],
                    "operator": best.get("operator_name"),
                    "extracted_facility_name": matched_extracted_name,
                    "all_extracted_facility_names": facility_names,
                    "url": final_url,
                    "title": display_title,
                    "source": source,
                    "published_date": published_date,
                    "summary": summary,
                    "sentiment": classification.get("sentiment"),
                    "article_type": classification.get("article_type"),
                    "match_score": match_score,
                })
        else:
            # No facility match -> still store at county level (facility_id = NULL)
            upsert_news_article(
                facility_id=None,
                county=county_from_article or county_label,
                title=display_title,
                source=source,
                url=final_url,
                published_date=published_date,
                snippet=db_snippet,
            )
            stats["articles_inserted"] += 1
            stats["unmatched_articles"] += 1
            unmatched.append({
                "county": county_label,
                "title": display_title,
                "url": final_url,
                "final_url": final_url,
                "reason": "no facility match",
                "facility_names_extracted": facility_names,
                "operators_mentioned": classification.get("operators_mentioned"),
                "summary": summary,
            })

    # Write unmatched
    UNMATCHED_PATH.write_text(json.dumps(unmatched, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("Wrote %d unmatched citations to %s", len(unmatched), UNMATCHED_PATH)

    # Build report
    facilities_by_id = {f["id"]: f for f in facilities}
    top10 = sorted(facility_link_counts.items(), key=lambda x: x[1], reverse=True)[:10]
    top10_named = []
    for fid, n in top10:
        f = facilities_by_id.get(fid)
        if f:
            top10_named.append({
                "facility_id": fid,
                "name": f["name"],
                "county": f["county"],
                "operator": f.get("operator_name"),
                "citation_count": n,
            })

    report = {
        "stats": stats,
        "top_facilities": top10_named,
        "matched_samples": matched_samples,
        "unmatched_path": str(UNMATCHED_PATH),
    }

    # Console summary
    print("\n" + "=" * 78)
    print("CITATION MATCHER REPORT")
    print("=" * 78)
    print(json.dumps(stats, indent=2))
    print("\nTop 10 facilities by citation count:")
    for r in top10_named:
        print(f"  {r['citation_count']:>3} | id={r['facility_id']:>4} | {r['operator'] or '-':<20} | {r['name']} ({r['county']})")
    print(f"\nUnmatched citations: {len(unmatched)} (written to {UNMATCHED_PATH})")
    print("\nSample matched citations (5):")
    for s in matched_samples:
        print(f"  - [{s['facility_name']}] ({s['operator']}) :: {s['title'][:80]}")
        print(f"      url: {s['url'][:100]}")
        print(f"      summary: {s['summary'][:120]}")
        print(f"      sentiment: {s['sentiment']} | type: {s['article_type']} | date: {s['published_date']}")
    print("=" * 78)

    return report


if __name__ == "__main__":
    run()
