"""Upload high-signal news articles to the Vertex RAG corpus.

Pulls the top ~150 news articles from `news_articles` filtered to a curated
whitelist of journalist-grade sources (Virginia Mercury, Cardinal News, WaPo,
Inside Climate News, Data Center Dynamics, Bisnow, etc.). For each row:

  1. Resolve the Google News redirect URL to its publisher canonical (via the
     news.google.com batchexecute decoder; falls back to the raw URL if decode
     fails).
  2. Fetch the article HTML with a polite Chrome UA + a 2-req/sec rate limit.
  3. Extract the body text via lxml, preferring an <article>/<main>/<div class=
     "article-body"> block over the document soup. Drops nav/footer/sidebar.
  4. On 403 / paywall / thin-text: log to unfetchable_news.json and either skip
     or fall back to the row's `snippet` IF the source is a known-paywalled
     publisher AND the snippet is > 200 chars (in practice, snippets are 50-141
     chars in this corpus, so skip dominates).
  5. Write the cleaned text to backend/data/cache/news_rag/{facility_or_county}/
     {slug}.txt with a metadata header (source, title, url, published_date,
     facility_id, county).
  6. Upload to the Vertex RAG corpus with display_name = NEWS_{facility_id or
     county_slug}_{shortslug}, skipping any display_name already in the corpus
     (idempotent on re-run).

Outputs:
  backend/data/rag_news_uploads.json   — full upload ledger
  backend/data/cache/news_rag/unfetchable_news.json — fetch failures

Usage:
  python -m services.rag_news_upload [--limit N] [--no-upload]
                                     [--refresh-fetch] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from dotenv import load_dotenv

log = logging.getLogger("rag_news_upload")
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")

BACKEND = Path(__file__).resolve().parent.parent
DB_PATH = BACKEND / "data" / "atlas.sqlite"
CACHE_ROOT = BACKEND / "data" / "cache" / "news_rag"
CACHE_ROOT.mkdir(parents=True, exist_ok=True)
LEDGER_PATH = BACKEND / "data" / "rag_news_uploads.json"
UNFETCHABLE_PATH = CACHE_ROOT / "unfetchable_news.json"
SMOKE_TEST_PATH = CACHE_ROOT / "smoke_test.md"

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

FETCH_TIMEOUT_S = 25.0
RATE_LIMIT_S = 0.5  # 2 req/sec polite ceiling
MAX_FILE_SIZE_BYTES = 100 * 1024  # 100 KB cap per article body (skip beyond)
MAX_DIRECT_UPLOAD_BYTES = 20 * 1024 * 1024
MIN_TEXT_LEN = 500             # below this, treat as thin / wrapper only
SNIPPET_FALLBACK_MIN = 200     # only fall back to snippet if it's at least this long

DISPLAY_PREFIX = "NEWS_"
LIMIT_DEFAULT = 200            # SQL LIMIT
TOP_INGEST_TARGET = 150        # spec says "top ~150"

# --- Curated high-signal whitelist (matches actual `source` strings in the
#     news_articles table; the user's spec is loosely worded so we expand a
#     little to capture obvious aliases like "The Washington Post"
#     vs "Washington Post" and "WTVR.com" vs "WTVR").
HIGH_SIGNAL_SOURCES = [
    # Virginia investigative / state policy
    "Virginia Mercury", "Cardinal News", "Inside Climate News",
    "Mother Jones", "Roanoke Times",
    # National daily / wires
    "Washington Post", "The Washington Post", "AP News", "apnews.com",
    "Reuters",
    # Virginia business / regional
    "Richmond BizSense", "Virginia Business", "virginiabusiness.com",
    # PWC / NoVA local
    "Prince William Times", "InsideNoVa.com", "FauquierNow",
    "Northern Virginia Magazine", "Loudoun Times-Mirror", "LoudounNow.com",
    # TV / radio
    "WUSA9", "NBC4 Washington", "WRIC ABC 8News", "WTVR.com",
    "WTOP", "WVIR", "WWBT", "WJLA", "FOX 5 DC", "VPM",
    # Industry trade press
    "Data Center Dynamics", "Bisnow", "Data Center Frontier",
    "Data Center Knowledge",
]

# Sources whose snippet we'd accept as a fallback when fetch is blocked.
PAYWALLED_SOURCES = {
    "Washington Post", "The Washington Post",
    "Bloomberg.com", "Financial Times",
    "Wall Street Journal", "Politico",
    "Richmond BizSense",
}

# Skip these URLs outright (aggregator / video / forum garbage). We do NOT
# include "/rss" or "/feed" here because Google News URLs always contain
# /rss/articles/ in the path -- decoding handles them.
URL_DENY_PATTERNS = (
    "/podcast/", "/podcasts/",
    "youtu.be", "youtube.com",
    "web.archive.org", "wayback-api",
)


# ============================================================
# Slug helpers
# ============================================================
def _slugify(text: str, max_len: int = 60) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text or "").strip("-").lower()
    if not s:
        s = "doc"
    return s[:max_len]


def _county_slug(county: str | None) -> str:
    if not county:
        return "va"
    return _slugify(county, 30) or "va"


def _short_title_slug(title: str, source: str | None = None) -> str:
    parts = []
    if source:
        parts.append(_slugify(source, 20))
    parts.append(_slugify(title or "article", 50))
    return "-".join(p for p in parts if p)


# ============================================================
# Google News URL decoder (batchexecute approach)
# ============================================================
class GNewsDecoder:
    """Resolve Google News redirect URLs to publisher canonical.

    Google News article URLs (`/rss/articles/{article_id}?oc=5`) are not a
    plain HTTP redirect; they serve a JS-driven HTML wrapper whose true target
    is delivered via the `batchexecute` POST endpoint. The decode uses the
    `Fbv4je` RPC, which takes the article_id + the `data-n-a-sg` signature +
    `data-n-a-ts` timestamp scraped off the wrapper page.

    We cache successful decodes for the lifetime of the run to avoid
    re-fetching the wrapper for repeated article_ids.
    """

    def __init__(self, client: httpx.Client):
        self.client = client
        self._cache: dict[str, str | None] = {}

    def decode(self, url: str) -> str | None:
        if "news.google.com" not in url:
            return url
        if url in self._cache:
            return self._cache[url]
        try:
            canonical = self._decode_via_batchexecute(url)
        except Exception as e:
            log.debug("gnews decode failed for %s: %s", url, e)
            canonical = None
        self._cache[url] = canonical
        return canonical

    def _decode_via_batchexecute(self, url: str) -> str | None:
        m = re.search(r"/articles/([^?]+)", url)
        if not m:
            return None
        article_id = m.group(1)

        # Step 1: fetch wrapper page to scrape sig/ts
        r = self.client.get(url, follow_redirects=True)
        if r.status_code != 200:
            return None
        sig_match = re.search(r'data-n-a-sg="([^"]+)"', r.text)
        ts_match = re.search(r'data-n-a-ts="([^"]+)"', r.text)
        if not sig_match or not ts_match:
            return None
        signature = sig_match.group(1)
        timestamp = ts_match.group(1)

        # Step 2: batchexecute call
        rpc_payload_inner = (
            '["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,'
            'null,null,null,null,null,0,1],"X","X",1,[1,1,1],1,1,null,0,0,'
            f'null,0],"{article_id}",{timestamp},"{signature}"]'
        )
        payload = [[["Fbv4je", rpc_payload_inner, None, "generic"]]]
        data = {"f.req": json.dumps(payload)}
        r2 = self.client.post(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute",
            data=data,
            headers={
                "Content-Type":
                    "application/x-www-form-urlencoded;charset=UTF-8"
            },
        )
        if r2.status_code != 200:
            return None
        # Response format: ")]}'\n<chunked>". We just want any http(s) URL
        # whose host is NOT a google property.
        urls = re.findall(r'https?://[^\\"\s]+', r2.text)
        for u in urls:
            host = urlparse(u).netloc
            if not host:
                continue
            if any(h in host for h in (
                    "google.com", "gstatic.com", "googleapis.com",
                    "googleusercontent.com", "googletagmanager.com")):
                continue
            # Strip trailing escape garbage
            return u.rstrip("\\")
        return None


# ============================================================
# Article body extraction
# ============================================================
def _extract_article_body(html: bytes, url: str) -> tuple[str, str]:
    """Return (title, body_text). Best-effort article-block extraction.

    Strategy:
      1. Drop nav/footer/aside/script/style/iframe/svg.
      2. Prefer the largest <article> tag, else <main>, else <div> with
         class contains 'article-body|story|post-content|entry-content|
         article__body'.
      3. Fallback: full <body>.text_content() w/ whitespace squashed.
    """
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        return "", ""

    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    if not title:
        og = soup.find("meta", attrs={"property": "og:title"})
        if og and og.get("content"):
            title = og["content"].strip()

    for tag in soup(["script", "style", "nav", "footer", "header",
                     "noscript", "form", "svg", "aside", "iframe",
                     "menu", "button", "input"]):
        tag.decompose()

    def _safe_attrs(el):
        """Return (class_str, id_str) lower-cased; tolerant of missing attrs."""
        try:
            cls = el.get("class")
            cls = " ".join(cls) if isinstance(cls, list) else (cls or "")
        except Exception:
            cls = ""
        try:
            eid = el.get("id") or ""
        except Exception:
            eid = ""
        return cls.lower(), eid.lower()

    # Drop common boilerplate by class/id
    BOILERPLATE_KEYWORDS = (
        "comments", "comment-form", "related", "newsletter", "subscribe",
        "promo", "ad-", "advertisement", "sidebar", "share-",
        "social", "footer", "header-nav", "site-header",
    )
    for el in list(soup.find_all(True)):
        if not hasattr(el, "get"):
            continue
        cls, eid = _safe_attrs(el)
        for kw in BOILERPLATE_KEYWORDS:
            if kw in cls or kw in eid:
                el.decompose()
                break

    candidates = []
    for tag_name in ("article", "main"):
        for el in soup.find_all(tag_name):
            txt = el.get_text("\n", strip=True)
            candidates.append((len(txt), tag_name, txt))
    # <div> with article-body-ish class
    for el in soup.find_all("div"):
        if not hasattr(el, "get"):
            continue
        cls, eid = _safe_attrs(el)
        hay = cls + " " + eid
        if any(k in hay for k in ("article-body", "article__body", "story",
                                  "post-content", "entry-content",
                                  "articlebody", "story-body")):
            txt = el.get_text("\n", strip=True)
            candidates.append((len(txt), "div", txt))

    body = ""
    if candidates:
        candidates.sort(reverse=True)
        body = candidates[0][2]

    if len(body) < MIN_TEXT_LEN:
        # Fall back to <body>
        body_el = soup.body or soup
        body = body_el.get_text("\n", strip=True)

    body = re.sub(r"\n{3,}", "\n\n", body)
    body = re.sub(r"[ \t]{2,}", " ", body)
    return title, body


# ============================================================
# DB query
# ============================================================
def _fetch_candidates(limit: int) -> list[dict]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    placeholders = ",".join("?" * len(HIGH_SIGNAL_SOURCES))
    rows = conn.execute(
        f"""SELECT id, facility_id, county, title, source, url, published_date,
                  snippet
            FROM news_articles
            WHERE source IN ({placeholders})
            ORDER BY (published_date IS NULL), published_date DESC,
                     fetched_at DESC
            LIMIT ?""",
        HIGH_SIGNAL_SOURCES + [limit],
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ============================================================
# Article fetch + cache
# ============================================================
def _local_path_for(facility_id: int | None, county: str | None,
                    slug: str) -> Path:
    bucket = (f"facility_{facility_id}" if facility_id else
              f"county_{_county_slug(county)}")
    d = CACHE_ROOT / bucket
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{slug}.txt"


def _build_text_header(row: dict, canonical_url: str | None) -> str:
    fac = row.get("facility_id")
    return (
        f"# Source: {row.get('source')}\n"
        f"# Title: {row.get('title')}\n"
        f"# URL: {canonical_url or row.get('url')}\n"
        f"# Original URL: {row.get('url')}\n"
        f"# Published: {row.get('published_date')}\n"
        f"# Facility ID: {fac if fac else 'county-level'}\n"
        f"# County: {row.get('county') or 'Virginia (statewide)'}\n"
        f"# Fetched: {datetime.now(timezone.utc).isoformat()}\n"
        f"# ---\n"
    )


def _fetch_article(client: httpx.Client, decoder: GNewsDecoder,
                   row: dict, refresh: bool = False) -> dict:
    """Fetch + extract + cache one article. Returns a dict with status."""
    title = row.get("title") or "article"
    source = row.get("source") or ""
    facility_id = row.get("facility_id")
    county = row.get("county")
    url = row.get("url") or ""

    short_slug = _short_title_slug(title, source)
    local_path = _local_path_for(facility_id, county, short_slug)

    # Idempotent: if cached + non-empty, reuse
    if local_path.exists() and local_path.stat().st_size > 0 and not refresh:
        return {
            "status": "cached",
            "row": row,
            "canonical_url": None,
            "local_path": local_path,
            "short_slug": short_slug,
            "size_bytes": local_path.stat().st_size,
        }

    if not url:
        return {"status": "skipped", "row": row, "reason": "no_url"}

    # Resolve canonical from Google News (or pass-through for direct URLs)
    canonical_url = url
    if "news.google.com" in url:
        decoded = decoder.decode(url)
        if not decoded:
            return {"status": "skipped", "row": row,
                    "reason": "gnews_decode_failed"}
        canonical_url = decoded

    # Now apply URL deny on the publisher canonical
    if any(p in canonical_url for p in URL_DENY_PATTERNS):
        return {"status": "skipped", "row": row, "reason": "url_deny",
                "canonical_url": canonical_url}

    # Fetch the publisher page
    try:
        r = client.get(canonical_url, follow_redirects=True)
    except httpx.HTTPError as e:
        return {"status": "skipped", "row": row,
                "reason": "fetch_error", "error": str(e)[:160],
                "canonical_url": canonical_url}

    if r.status_code in (401, 403, 451, 429):
        # Try snippet fallback for paywalled sources only
        snippet = (row.get("snippet") or "").strip()
        if (source in PAYWALLED_SOURCES
                and len(snippet) >= SNIPPET_FALLBACK_MIN):
            header = _build_text_header(row, canonical_url)
            local_path.write_text(
                header + f"\n[PAYWALLED -- snippet fallback only]\n\n{snippet}\n",
                encoding="utf-8")
            return {
                "status": "snippet_fallback",
                "row": row,
                "canonical_url": canonical_url,
                "local_path": local_path,
                "short_slug": short_slug,
                "size_bytes": local_path.stat().st_size,
            }
        return {"status": "skipped", "row": row,
                "reason": f"http_{r.status_code}",
                "canonical_url": canonical_url}

    if r.status_code >= 400:
        return {"status": "skipped", "row": row,
                "reason": f"http_{r.status_code}",
                "canonical_url": canonical_url}

    body_bytes = r.content
    if len(body_bytes) > 1_500_000:
        # Skip extremely large embedded-video / aggregator pages
        return {"status": "skipped", "row": row, "reason": "page_too_large",
                "canonical_url": canonical_url, "size_bytes": len(body_bytes)}

    extracted_title, body_text = _extract_article_body(body_bytes,
                                                      canonical_url)

    if len(body_text) < MIN_TEXT_LEN:
        # Try snippet fallback for paywalled sources
        snippet = (row.get("snippet") or "").strip()
        if (source in PAYWALLED_SOURCES
                and len(snippet) >= SNIPPET_FALLBACK_MIN):
            header = _build_text_header(row, canonical_url)
            local_path.write_text(
                header
                + f"\n[THIN PAGE -- snippet fallback]\n\n{snippet}\n",
                encoding="utf-8")
            return {
                "status": "snippet_fallback",
                "row": row,
                "canonical_url": canonical_url,
                "local_path": local_path,
                "short_slug": short_slug,
                "size_bytes": local_path.stat().st_size,
            }
        return {"status": "skipped", "row": row, "reason": "thin_text",
                "size_bytes": len(body_text),
                "canonical_url": canonical_url}

    # Write to disk
    header = _build_text_header(row, canonical_url)
    full = header + body_text
    if len(full.encode("utf-8")) > MAX_FILE_SIZE_BYTES:
        # Truncate to first ~100KB at a paragraph boundary
        budget = MAX_FILE_SIZE_BYTES - len(header.encode("utf-8")) - 200
        # Find a paragraph boundary near budget
        cut = body_text[:budget]
        last_para = cut.rfind("\n\n")
        if last_para > budget // 2:
            cut = cut[:last_para]
        full = header + cut + "\n\n[TRUNCATED at 100KB cap]\n"

    local_path.write_text(full, encoding="utf-8")
    log.info("Fetched %s (%d KB)  %s",
             source, local_path.stat().st_size // 1024,
             canonical_url[:120])
    return {
        "status": "fetched",
        "row": row,
        "canonical_url": canonical_url,
        "local_path": local_path,
        "short_slug": short_slug,
        "size_bytes": local_path.stat().st_size,
    }


# ============================================================
# Vertex RAG helpers
# ============================================================
def _vertex_init():
    import vertexai
    project = os.getenv("GCP_PROJECT_ID")
    region = os.getenv("GCP_REGION", "us-central1")
    if not project:
        raise RuntimeError("GCP_PROJECT_ID env var missing.")
    vertexai.init(project=project, location=region)


def _corpus_name() -> str:
    n = os.getenv("VERTEX_RAG_CORPUS")
    if not n:
        raise RuntimeError("VERTEX_RAG_CORPUS env var missing.")
    return n


def _existing_display_names(rag, corpus: str) -> set[str]:
    out: set[str] = set()
    try:
        for f in rag.list_files(corpus_name=corpus):
            if f.display_name:
                out.add(f.display_name)
    except Exception as e:
        log.warning("list_files failed: %s", e)
    return out


def _display_name_for(row: dict, short_slug: str) -> str:
    facility_id = row.get("facility_id")
    if facility_id:
        prefix = f"{DISPLAY_PREFIX}{facility_id}"
    else:
        prefix = f"{DISPLAY_PREFIX}{_county_slug(row.get('county'))}"
    name = f"{prefix}_{short_slug}"
    # Vertex RAG display_name cap ~ 240 chars
    return name[:240]


def _upload_one(rag, corpus: str, path: Path, display_name: str,
                description: str) -> dict:
    try:
        log.info("UPLOAD %s (%d KB)", display_name,
                 path.stat().st_size // 1024)
        res = rag.upload_file(
            corpus_name=corpus,
            path=str(path),
            display_name=display_name,
            description=description,
        )
        return {
            "display_name": display_name,
            "rag_file_name": getattr(res, "name", None),
            "status": "uploaded",
            "size_bytes": path.stat().st_size,
            "indexed_at": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as e:
        return {"display_name": display_name, "status": "failed",
                "error": str(e)[:200]}


# ============================================================
# Main pipeline
# ============================================================
def run(limit: int = LIMIT_DEFAULT, do_upload: bool = True,
        refresh_fetch: bool = False, dry_run: bool = False) -> dict:
    load_dotenv(dotenv_path=BACKEND / ".env")

    log.info("Pulling top %d high-signal candidates from news_articles", limit)
    candidates = _fetch_candidates(limit)
    log.info("Got %d candidate rows", len(candidates))

    if dry_run:
        for c in candidates[:10]:
            log.info("DRY %s | %s | %s | %s",
                     c.get("source"), c.get("county"),
                     (c.get("title") or "")[:80],
                     c.get("url")[:80])
        return {"dry_run": True, "candidate_count": len(candidates)}

    fetch_log: list[dict] = []
    unfetchable: list[dict] = []

    headers = {
        "User-Agent": CHROME_UA,
        "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "*/*;q=0.8"),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
    }

    with httpx.Client(timeout=FETCH_TIMEOUT_S, follow_redirects=True,
                      headers=headers) as client:
        decoder = GNewsDecoder(client)
        n_ingested_target = 0
        for i, row in enumerate(candidates):
            if i > 0:
                time.sleep(RATE_LIMIT_S)
            result = _fetch_article(client, decoder, row,
                                    refresh=refresh_fetch)
            status = result.get("status")
            if status in ("fetched", "cached", "snippet_fallback"):
                fetch_log.append(result)
                n_ingested_target += 1
                if n_ingested_target >= TOP_INGEST_TARGET:
                    log.info("Hit TOP_INGEST_TARGET=%d -- stopping fetch",
                             TOP_INGEST_TARGET)
                    break
            else:
                unfetchable.append({
                    "id": row.get("id"),
                    "source": row.get("source"),
                    "title": (row.get("title") or "")[:160],
                    "url": row.get("url"),
                    "reason": result.get("reason"),
                    "error": result.get("error"),
                    "canonical_url": result.get("canonical_url"),
                })

    UNFETCHABLE_PATH.write_text(
        json.dumps({"count": len(unfetchable), "items": unfetchable},
                   indent=2),
        encoding="utf-8",
    )
    log.info("Fetch complete: %d ok, %d unfetchable",
             len(fetch_log), len(unfetchable))

    if not do_upload:
        return {
            "summary": {"fetched": len(fetch_log),
                        "unfetchable": len(unfetchable),
                        "uploaded": 0, "skipped_existing": 0, "failed": 0},
            "fetched_items": [
                {"display_name_preview": _display_name_for(r["row"],
                                                           r["short_slug"]),
                 "local_path": str(r["local_path"]),
                 "size_bytes": r["size_bytes"]}
                for r in fetch_log
            ],
            "unfetchable": unfetchable,
        }

    # Vertex upload
    _vertex_init()
    from vertexai import rag
    corpus = _corpus_name()
    log.info("Corpus: %s", corpus)
    existing = _existing_display_names(rag, corpus)
    log.info("Corpus has %d existing display_names", len(existing))

    uploads: list[dict] = []
    for r in fetch_log:
        row = r["row"]
        display = _display_name_for(row, r["short_slug"])
        if display in existing:
            log.info("SKIP %s -- already in corpus", display)
            uploads.append({"display_name": display, "status": "exists",
                            "source_url": r.get("canonical_url"),
                            "size_bytes": r["size_bytes"],
                            "facility_id": row.get("facility_id"),
                            "county": row.get("county"),
                            "source": row.get("source"),
                            "published_date": row.get("published_date")})
            continue

        path = r["local_path"]
        description = (
            f"News article -- {row.get('source')} -- "
            f"'{(row.get('title') or '')[:120]}' -- "
            f"published {row.get('published_date')} -- "
            f"facility_id={row.get('facility_id') or 'NULL'} -- "
            f"county={row.get('county') or 'statewide'} -- "
            f"url={r.get('canonical_url') or row.get('url')}"
        )
        rec = _upload_one(rag, corpus, path, display, description)
        rec["source_url"] = r.get("canonical_url") or row.get("url")
        rec["facility_id"] = row.get("facility_id")
        rec["county"] = row.get("county")
        rec["source"] = row.get("source")
        rec["published_date"] = row.get("published_date")
        uploads.append(rec)
        # Polite to Vertex RAG
        time.sleep(0.5)

    summary = {
        "fetched": len(fetch_log),
        "unfetchable": len(unfetchable),
        "candidates_considered": len(candidates),
        "uploaded": sum(1 for u in uploads if u.get("status") == "uploaded"),
        "skipped_existing": sum(1 for u in uploads
                                if u.get("status") == "exists"),
        "failed": sum(1 for u in uploads if u.get("status") == "failed"),
    }
    result = {
        "corpus_name": corpus,
        "summary": summary,
        "uploads": uploads,
        "unfetchable_count": len(unfetchable),
    }
    LEDGER_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    log.info("Wrote %s -- %s", LEDGER_PATH, summary)
    return result


# ============================================================
# CLI
# ============================================================
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=LIMIT_DEFAULT,
                    help="SQL LIMIT for candidate rows from news_articles.")
    ap.add_argument("--no-upload", action="store_true",
                    help="Skip Vertex RAG upload; just cache fetches.")
    ap.add_argument("--refresh-fetch", action="store_true",
                    help="Ignore cache and refetch all sources.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Print candidate list, do not fetch.")
    args = ap.parse_args()
    s = run(limit=args.limit, do_upload=not args.no_upload,
            refresh_fetch=args.refresh_fetch, dry_run=args.dry_run)
    print(json.dumps(s.get("summary") or s, indent=2))
