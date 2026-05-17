"""Upload Virginia-state policy + ratepayer sources to the Vertex RAG corpus.

Sources are aggregated from:
  - data/why_virginia_deep.json (deep research themes/facts/urls)
  - data/state_policy.json (curated VA legislative + SCC sources)
  - data/energy_ratepayer.json (Dominion IRP, PJM auction, Sierra Club, etc.)
  - A hand-curated baseline list of high-signal authoritative URLs.

For each URL we:
  1. Filter to authoritative hosts (.gov / state policy / advocacy whitepapers /
     PJM auction reports), drop trade-press / vendor blogs that already live
     in the `news_articles` SQL table.
  2. Fetch with a polite Chrome UA + a small rate-limiter. PDFs go through
     direct download + size-split (>20MB) via pypdf. HTML pages get text-
     stripped with BeautifulSoup + saved as .txt with a source header.
  3. Upload to the Vertex RAG corpus with `display_name = VA_POLICY_{slug}`,
     skipping any display_name that's already in the corpus (idempotent).
  4. Write the ingestion ledger to `data/rag_va_policy_uploads.json` with
     {resource_name, display_name, source_url, file_size, indexed_at}.

Files > 100 MB are skipped. 403 / anti-bot domains are logged to
`unfetchable_policy_sources.json` rather than aborting.

Usage:
    python -m services.rag_va_policy_upload [--limit N] [--dry-run]
                                            [--no-upload] [--refresh-fetch]
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from dotenv import load_dotenv

log = logging.getLogger("rag_va_policy_upload")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BACKEND = Path(__file__).resolve().parent.parent
CACHE_DIR = BACKEND / "data" / "cache" / "va_policy_rag"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

OUT_PATH = BACKEND / "data" / "rag_va_policy_uploads.json"
UNFETCHABLE_PATH = CACHE_DIR / "unfetchable_policy_sources.json"

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

MAX_DIRECT_UPLOAD_BYTES = 20 * 1024 * 1024     # Vertex RAG ~25MB cap
MAX_FILE_SIZE_BYTES = 100 * 1024 * 1024        # skip anything over 100 MB
FETCH_TIMEOUT_S = 45.0
RATE_LIMIT_S = 0.5                              # 2 req/sec polite ceiling

# ---------- baseline URL set ----------
# Augmenting / overlapping the deep-research URLs. Always tried regardless
# of whether deep_research file is present.
BASELINE_URLS: list[str] = [
    # JLARC primary report -- may already be in corpus
    "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf",
    # Dominion 2024 IRP - landing page; we'll try to discover linked PDFs
    "https://www.dominionenergy.com/about/our-company/irp",
    # PJM 2025/26 base residual auction report
    "https://www.pjm.com/-/media/DotCom/markets-ops/rpm/rpm-auction-info/"
    "2025-2026/2025-2026-base-residual-auction-report.pdf",
    # Sierra Club VA "Unconstrained Demand"
    "https://img.vasierra.club/UnconstrainedDemand_SinglePage.pdf",
    # VACo Loudoun brief
    "https://www.vaco.org/wp-content/uploads/2025/11/"
    "Loudoun-County-Data-VERY-SHORT-Center-Brief-Oct-20-2025.pdf",
    # SCC data center initiatives fact sheet
    "https://www.scc.virginia.gov/media/sccvirginiagov-home/about-the-scc/"
    "fact-sheets/scc-data-center-initiatives-02-2026.pdf",
    # VA admin code 9VAC5-80 (HTML)
    "https://law.lis.virginia.gov/admincode/title9/agency5/chapter80/",
    # Sierra Club VA local guidelines for data centers
    "https://www.sierraclub.org/virginia/local-guidelines-data-centers",
    # Clean Virginia Dominion 2025 Rate Case alert (PDF)
    "https://www.cleanvirginia.org/wp-content/uploads/2025/06/"
    "Dominions-2025-Rate-Case-Issue-Alert.pdf",
    # JLARC landing page (HTML companion to PDF) -- may surface meta-context
    "https://jlarc.virginia.gov/landing-2024-data-centers-in-virginia.asp",
    # Loudoun .gov data center pages
    "https://www.loudoun.gov/datacenters",
]

# Hosts that serve a JS-only SPA shell -- skip them rather than capturing
# empty body. Bill text + SCC press releases get covered via the synthetic
# summary docs from state_policy.json + energy_ratepayer.json.
SPA_HOSTS = (
    "lis.virginia.gov",
    "scc.virginia.gov",
)

# ---------- host allow / deny filters ----------
ALLOW_HOST_SUBSTRINGS = (
    ".gov",
    "jlarc.virginia",
    "scc.virginia",
    "lis.virginia",
    "law.lis.virginia",
    "virginiageneralassembly",
    "deq.virginia",
    "vedp.org",
    "sierraclub.org",
    "vasierra.club",
    "pecva.org",
    "vaco.org",
    "pjm.com",
    "cleanvirginia.org",
    "selc.org",
    "loudoun.gov",
    "loudoun.gov/DocumentCenter",
    "biz.loudoun.gov",
    "pwconserve.org",
    "protectpwc.org",
    "battlefields.org",
    "dominionenergy.com",  # IRP page only
    "oag.state.va.us",
    "law.cornell.edu",       # used for cited CFR / VA Code fallback
    "irs.gov",
    "datacenters.virginia.gov",
    "energy.virginia.gov",
)

DENY_HOST_SUBSTRINGS = (
    # Trade press + general news -- already in news_articles table
    "dailyprogress.com",
    "virginiabusiness.com",
    "loudounnow.com",
    "datacenterfrontier.com",
    "utilitydive.com",
    "insideclimatenews",
    "virginiamercury.com",
    "arlnow.com",
    "shovels.ai",                # already cited but is trade analysis
    # Wikis + general info pages
    "wikipedia.org",
    "submarinecablemap.com",
    "netchoice.org",             # advocacy blog
    "eprinc.org",                # think-tank blog
    # Vendor blogs
    "cloud.google.com",
    "telxius.com",
    # Aggregator catalogs
    "baxtel.com",
    # Anti-bot domains we have proven cannot scrape
    "ecode360.com",
)


# ---------- helpers ----------
def _slugify(text: str, max_len: int = 80) -> str:
    """Lower-case alnum + hyphens, single-hyphenated, truncated."""
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    if not s:
        s = "doc"
    return s[:max_len]


def _url_slug(url: str) -> str:
    u = urlparse(url)
    host = (u.netloc or "").replace("www.", "")
    host_slug = _slugify(host, 40)
    # Last meaningful path component
    parts = [p for p in u.path.split("/") if p]
    tail = parts[-1] if parts else "root"
    tail = re.sub(r"\.(pdf|html?|asp|aspx)$", "", tail, flags=re.I)
    tail_slug = _slugify(tail, 80)
    slug = f"{host_slug}_{tail_slug}".strip("_")
    return slug[:120]


def _is_authoritative(url: str) -> bool:
    host = (urlparse(url).netloc or "").lower()
    if not host:
        return False
    for deny in DENY_HOST_SUBSTRINGS:
        if deny in host:
            return False
    # SPA hosts: only allow direct .pdf endpoints; HTML shells are useless.
    for spa in SPA_HOSTS:
        if spa in host and not url.lower().endswith(".pdf"):
            return False
    for allow in ALLOW_HOST_SUBSTRINGS:
        if allow in host:
            return True
    return False


def _looks_like_pdf(url: str, content_type: str | None = None) -> bool:
    if url.lower().endswith(".pdf"):
        return True
    if content_type and "pdf" in content_type.lower():
        return True
    return False


def _build_synthetic_summary_files() -> list[dict]:
    """Render the curated JSON knowledge bases as plain-text RAG-friendly
    documents. These cover the LIS bill texts + SCC orders + JLARC findings +
    Dominion IRP + PJM auctions + advocacy stances that the JS-rendered .gov
    pages cannot supply via simple HTTP scraping.

    Returns a list of {url, local_path, kind, title, size_bytes, content_type}
    dicts shaped like _fetch() outputs so the rest of the pipeline can treat
    them identically.
    """
    out: list[dict] = []
    specs = [
        ("state_policy.json", "Virginia State Policy + Legislation Compendium",
         "synthetic_state_policy_summary"),
        ("energy_ratepayer.json", "Virginia Energy + Ratepayer Compendium",
         "synthetic_energy_ratepayer_summary"),
        ("why_virginia_deep.json", "Why Virginia is the Data-Center Capital (deep research compendium)",
         "synthetic_why_virginia_deep"),
    ]
    for fname, doc_title, slug in specs:
        p = BACKEND / "data" / fname
        if not p.exists():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            log.warning("Could not parse %s: %s", fname, e)
            continue

        # Pretty-print the JSON with section headers; preserve dollar figures.
        rendered = _render_json_as_markdown(doc_title, fname, data)
        out_path = CACHE_DIR / f"{slug}.txt"
        out_path.write_text(rendered, encoding="utf-8")
        out.append({
            "url": f"hyperscope://data/{fname}",
            "local_path": out_path,
            "kind": "text",
            "title": doc_title,
            "size_bytes": out_path.stat().st_size,
            "content_type": "text/plain",
            "synthetic": True,
            "synthetic_slug": slug,
        })
        log.info("Synthesized %s (%d chars from %s)",
                 out_path.name, out_path.stat().st_size, fname)
    return out


def _render_json_as_markdown(title: str, source_file: str, data: dict) -> str:
    """Walk a nested JSON dict/list and render as a flat markdown doc.

    Keeps source links inline, formats lists with bullets, and preserves
    money/year/section strings verbatim. Designed for high signal-to-noise
    when chunked by Vertex RAG.
    """
    lines = [
        f"# {title}",
        f"# Source file: backend/data/{source_file}",
        f"# Generated: {datetime.now(timezone.utc).isoformat()}",
        "# This document is a synthetic compilation of authoritative VA "
        "state policy, SCC orders, JLARC findings, Dominion IRP context, "
        "PJM auction figures, and advocacy-group positions, derived from "
        "the hyperscope curated knowledge base.",
        "",
    ]

    def render(node, depth=0):
        prefix = "  " * depth
        if isinstance(node, dict):
            for k, v in node.items():
                if k.startswith("_"):
                    continue
                if isinstance(v, (str, int, float)) and v not in (None, ""):
                    lines.append(f"{prefix}- **{k}**: {v}")
                elif isinstance(v, (dict, list)):
                    lines.append(f"{prefix}- **{k}**:")
                    render(v, depth + 1)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (str, int, float)):
                    lines.append(f"{prefix}- {item}")
                elif isinstance(item, dict):
                    name = item.get("name") or item.get("title") or item.get("id") or ""
                    if name:
                        lines.append(f"{prefix}- **{name}**")
                        render({k: v for k, v in item.items()
                                if k not in ("name", "title")}, depth + 1)
                    else:
                        render(item, depth + 1)
                elif isinstance(item, list):
                    render(item, depth + 1)

    render(data)
    return "\n".join(lines)


def _collect_candidate_urls() -> list[str]:
    """Merge deep_research + state_policy + energy_ratepayer + baseline."""
    urls: set[str] = set(BASELINE_URLS)

    # why_virginia_deep.json
    deep_path = BACKEND / "data" / "why_virginia_deep.json"
    if deep_path.exists():
        try:
            data = json.loads(deep_path.read_text(encoding="utf-8"))
            for theme in data.get("themes", []) or []:
                for fact in theme.get("facts", []) or []:
                    u = fact.get("url")
                    if u and isinstance(u, str):
                        urls.add(u)
        except Exception as e:
            log.warning("Failed to parse why_virginia_deep.json: %s", e)

    # state_policy + energy_ratepayer (any http URL in any nested field)
    for fname in ("state_policy.json", "energy_ratepayer.json"):
        p = BACKEND / "data" / fname
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue

        def walk(o):
            if isinstance(o, dict):
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
            elif isinstance(o, str) and o.startswith("http"):
                urls.add(o.strip())

        walk(d)

    cleaned = []
    for u in urls:
        if not _is_authoritative(u):
            log.debug("Drop (non-authoritative): %s", u)
            continue
        cleaned.append(u)
    return sorted(cleaned)


def _normalize_text(html_bytes: bytes) -> tuple[str, str]:
    """Extract title + readable text from HTML bytes.

    Returns (title, plain_text). Drops nav/footer/script/style.
    """
    soup = BeautifulSoup(html_bytes, "lxml")
    title = (soup.title.string if soup.title and soup.title.string else "").strip()
    for tag in soup(["script", "style", "nav", "footer", "header",
                     "noscript", "form", "svg", "aside", "iframe"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = main.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return title, text


def _split_pdf_to_chunks(src: Path, max_bytes: int = MAX_DIRECT_UPLOAD_BYTES) -> list[Path]:
    """Split a large PDF into N smaller PDFs under max_bytes."""
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(str(src))
    src_size = src.stat().st_size
    n_pages = len(reader.pages)
    avg_page = src_size / max(n_pages, 1)
    target_pages = max(1, int((max_bytes * 0.7) / avg_page))
    parts: list[Path] = []
    part_idx = 0
    for start in range(0, n_pages, target_pages):
        end = min(start + target_pages, n_pages)
        writer = PdfWriter()
        for p in range(start, end):
            writer.add_page(reader.pages[p])
        part_path = src.with_name(f"{src.stem}__part{part_idx:02d}.pdf")
        with open(part_path, "wb") as fh:
            writer.write(fh)
        if part_path.stat().st_size > max_bytes and (end - start) > 1:
            sub = _split_pdf_to_chunks(part_path, max_bytes=max_bytes)
            part_path.unlink(missing_ok=True)
            parts.extend(sub)
        else:
            parts.append(part_path)
        part_idx += 1
    return parts


def _fetch(url: str, refresh: bool = False) -> dict | None:
    """Download URL into cache. Returns metadata dict or None on skip/error.

    Output schema:
      {"url", "local_path", "kind" ("pdf"|"text"), "title", "size_bytes",
       "content_type"}
    """
    slug = _url_slug(url)
    # PDF path
    is_pdf_hint = _looks_like_pdf(url)
    pdf_path = CACHE_DIR / f"{slug}.pdf"
    txt_path = CACHE_DIR / f"{slug}.txt"
    if not refresh:
        if pdf_path.exists() and pdf_path.stat().st_size > 0:
            return {"url": url, "local_path": pdf_path, "kind": "pdf",
                    "title": slug, "size_bytes": pdf_path.stat().st_size,
                    "content_type": "application/pdf", "cached": True}
        if txt_path.exists() and txt_path.stat().st_size > 0:
            # try reading title from first line
            title = ""
            try:
                with open(txt_path, "r", encoding="utf-8") as fh:
                    head = fh.readline()
                    title = head.replace("# Title:", "").strip()
            except Exception:
                pass
            return {"url": url, "local_path": txt_path, "kind": "text",
                    "title": title or slug,
                    "size_bytes": txt_path.stat().st_size,
                    "content_type": "text/plain", "cached": True}

    headers = {
        "User-Agent": CHROME_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
                  "application/pdf;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        # Note: explicitly skip brotli ('br') because httpx 0.28 does not
        # auto-decompress brotli responses, which corrupts PDFs from servers
        # that prefer brotli (e.g., scc.virginia.gov).
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
    }
    try:
        with httpx.Client(timeout=FETCH_TIMEOUT_S, follow_redirects=True,
                          headers=headers) as client:
            resp = client.get(url)
            if resp.status_code in (401, 403, 451):
                log.warning("Skipping %s -- HTTP %d (anti-bot)", url, resp.status_code)
                return {"url": url, "skipped": True, "status_code": resp.status_code,
                        "reason": "anti_bot"}
            if resp.status_code >= 400:
                log.warning("Skipping %s -- HTTP %d", url, resp.status_code)
                return {"url": url, "skipped": True, "status_code": resp.status_code,
                        "reason": "http_error"}
            content_type = resp.headers.get("content-type", "")
            body = resp.content
            if len(body) > MAX_FILE_SIZE_BYTES:
                log.warning("Skipping %s -- %d MB exceeds cap", url,
                            len(body) // 1_000_000)
                return {"url": url, "skipped": True,
                        "reason": "too_large", "size_bytes": len(body)}

            if is_pdf_hint or _looks_like_pdf(url, content_type):
                pdf_path.write_bytes(body)
                log.info("Fetched PDF  %s (%d KB)", url, len(body) // 1024)
                return {"url": url, "local_path": pdf_path, "kind": "pdf",
                        "title": slug, "size_bytes": len(body),
                        "content_type": content_type}

            # HTML / text fallback
            title, text = _normalize_text(body)
            if len(text) < 800:
                log.warning("Skipping %s -- extracted text too short (%d chars)",
                            url, len(text))
                return {"url": url, "skipped": True, "reason": "thin_text",
                        "size_bytes": len(text)}
            header = (
                f"# Source: {url}\n"
                f"# Title: {title}\n"
                f"# Fetched: {datetime.now(timezone.utc).isoformat()}\n\n"
            )
            txt_path.write_text(header + text, encoding="utf-8")
            log.info("Fetched HTML %s -> %s (%d chars)", url, txt_path.name,
                     len(text))
            return {"url": url, "local_path": txt_path, "kind": "text",
                    "title": title or slug,
                    "size_bytes": txt_path.stat().st_size,
                    "content_type": content_type}
    except httpx.RequestError as e:
        log.warning("Fetch failed for %s -- %s", url, e)
        return {"url": url, "skipped": True, "reason": "fetch_error",
                "error": str(e)[:200]}
    except Exception as e:
        log.warning("Unexpected fetch error for %s -- %s", url, e)
        return {"url": url, "skipped": True, "reason": "unexpected",
                "error": str(e)[:200]}


def _vertex_rag():
    import vertexai
    from vertexai import rag
    project = os.getenv("GCP_PROJECT_ID")
    region = os.getenv("GCP_REGION", "us-central1")
    vertexai.init(project=project, location=region)
    return rag


def _get_corpus_name() -> str:
    name = os.getenv("VERTEX_RAG_CORPUS")
    if not name:
        raise RuntimeError("VERTEX_RAG_CORPUS env var missing.")
    return name


def _existing_display_names(rag, corpus_name: str) -> set[str]:
    existing: set[str] = set()
    try:
        for f in rag.list_files(corpus_name=corpus_name):
            if f.display_name:
                existing.add(f.display_name)
    except Exception as e:
        log.warning("list_files failed: %s", e)
    return existing


def _upload_one(rag, corpus_name: str, path: Path, display_name: str,
                source_url: str, description: str) -> dict:
    """Upload a single file, handling PDF size-splitting."""
    size = path.stat().st_size
    if size <= MAX_DIRECT_UPLOAD_BYTES:
        try:
            log.info("UPLOAD %s (%d KB)", display_name, size // 1024)
            res = rag.upload_file(
                corpus_name=corpus_name,
                path=str(path),
                display_name=display_name,
                description=description,
            )
            return {
                "display_name": display_name,
                "resource_name": getattr(res, "name", None),
                "status": "uploaded",
                "size_bytes": size,
                "source_url": source_url,
                "indexed_at": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as e:
            log.warning("FAIL upload %s: %s", display_name, str(e)[:200])
            return {"display_name": display_name, "status": "failed",
                    "error": str(e)[:200], "source_url": source_url}

    # Split path (PDF only)
    if path.suffix.lower() != ".pdf":
        # Oversized non-PDF -- skip (unlikely for our cache)
        log.warning("Oversized non-PDF skipped: %s (%d KB)", path.name,
                    size // 1024)
        return {"display_name": display_name, "status": "too_large",
                "size_bytes": size, "source_url": source_url}

    log.info("SPLIT %s (%d KB) -- exceeds %d KB cap", display_name,
             size // 1024, MAX_DIRECT_UPLOAD_BYTES // 1024)
    try:
        parts = _split_pdf_to_chunks(path)
    except Exception as e:
        log.warning("FAIL split %s: %s", display_name, str(e)[:200])
        return {"display_name": display_name, "status": "split_failed",
                "error": str(e)[:200], "source_url": source_url}

    results = []
    for idx, p in enumerate(parts):
        part_name = f"{display_name}_part{idx:02d}"[:240]
        try:
            log.info("UPLOAD %s (%d KB)", part_name, p.stat().st_size // 1024)
            res = rag.upload_file(
                corpus_name=corpus_name,
                path=str(p),
                display_name=part_name,
                description=description + f" (part {idx + 1}/{len(parts)})",
            )
            results.append({
                "display_name": part_name,
                "resource_name": getattr(res, "name", None),
                "status": "uploaded",
                "size_bytes": p.stat().st_size,
                "source_url": source_url,
                "indexed_at": datetime.now(timezone.utc).isoformat(),
                "is_split_part": True,
                "parent_display_name": display_name,
            })
        except Exception as e:
            log.warning("FAIL upload %s: %s", part_name, str(e)[:200])
            results.append({"display_name": part_name, "status": "failed",
                            "error": str(e)[:200], "source_url": source_url})
        finally:
            try:
                p.unlink()
            except OSError:
                pass
    return {"display_name": display_name, "status": "split_uploaded",
            "parts": results, "source_url": source_url}


def run(limit: int | None = None, do_upload: bool = True,
        refresh_fetch: bool = False) -> dict:
    load_dotenv(dotenv_path=BACKEND / ".env")

    candidate_urls = _collect_candidate_urls()
    log.info("Candidate URLs after filter: %d", len(candidate_urls))
    if limit:
        candidate_urls = candidate_urls[:limit]

    fetch_results: list[dict] = []
    unfetchable: list[dict] = []
    # Synthetic compendium docs first -- always present, always upload.
    fetch_results.extend(_build_synthetic_summary_files())
    for i, url in enumerate(candidate_urls):
        if i > 0:
            time.sleep(RATE_LIMIT_S)
        result = _fetch(url, refresh=refresh_fetch)
        if result is None:
            unfetchable.append({"url": url, "reason": "no_result"})
            continue
        if result.get("skipped"):
            unfetchable.append(result)
        else:
            fetch_results.append(result)

    UNFETCHABLE_PATH.write_text(
        json.dumps({"count": len(unfetchable), "items": unfetchable}, indent=2),
        encoding="utf-8",
    )
    log.info("Fetch complete -- %d ok, %d unfetchable",
             len(fetch_results), len(unfetchable))

    if not do_upload:
        return {
            "summary": {"fetched": len(fetch_results),
                        "unfetchable": len(unfetchable),
                        "uploaded": 0, "skipped_existing": 0,
                        "failed": 0},
            "fetch_results": [{"url": r["url"],
                               "local_path": str(r["local_path"]),
                               "kind": r["kind"]}
                              for r in fetch_results],
            "unfetchable": unfetchable,
        }

    rag = _vertex_rag()
    corpus_name = _get_corpus_name()
    log.info("Using corpus: %s", corpus_name)
    existing = _existing_display_names(rag, corpus_name)
    log.info("Corpus has %d existing files", len(existing))

    uploads: list[dict] = []
    for r in fetch_results:
        path = r["local_path"]
        slug = r.get("synthetic_slug") or _url_slug(r["url"])
        display = f"VA_POLICY_{slug}"[:240]
        if display in existing:
            log.info("SKIP %s -- already in corpus", display)
            uploads.append({"display_name": display, "status": "exists",
                            "source_url": r["url"],
                            "size_bytes": r["size_bytes"]})
            continue
        description = (
            f"Virginia state policy / energy / ratepayer source -- {r['url']} -- "
            f"kind={r['kind']} -- title={r.get('title', '')[:120]}"
        )
        u = _upload_one(rag, corpus_name, path, display, r["url"], description)
        if u.get("status") == "split_uploaded":
            uploads.extend(u.get("parts", []))
        else:
            uploads.append(u)

    summary = {
        "fetched": len(fetch_results),
        "unfetchable": len(unfetchable),
        "uploaded": sum(1 for u in uploads if u.get("status") == "uploaded"),
        "skipped_existing": sum(1 for u in uploads if u.get("status") == "exists"),
        "failed": sum(1 for u in uploads if u.get("status") == "failed"),
        "split_uploaded": sum(1 for u in uploads
                              if u.get("status") == "uploaded" and u.get("is_split_part")),
    }
    result = {
        "corpus_name": corpus_name,
        "summary": summary,
        "uploads": uploads,
        "unfetchable": unfetchable,
    }
    OUT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    log.info("Wrote %s -- summary=%s", OUT_PATH, summary)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--no-upload", action="store_true",
                    help="Skip Vertex RAG upload; just cache fetches.")
    ap.add_argument("--refresh-fetch", action="store_true",
                    help="Ignore cache and refetch all sources.")
    args = ap.parse_args()
    s = run(limit=args.limit, do_upload=not args.no_upload,
            refresh_fetch=args.refresh_fetch)
    print(json.dumps(s.get("summary"), indent=2))
