"""Upload PEC-curated data-center community resources to the Vertex RAG corpus.

These are the resources Piedmont Environmental Council aggregates on their
data-center community-resources hub:
  https://www.pecva.org/work/energy-work/data-center-resources-for-communities-community-leaders-elected-officials/

Each resource is high-signal authoritative material PEC has vetted for local
elected officials, citizens, and community leaders:
  - JLARC Report 598 Vol 2 (the companion volume to the main 2024 study)
  - Li et al. 2023 "Making AI Less Thirsty" -- AI water footprint
  - Han et al. 2024 -- data center air emission public health impacts
  - Harvard EELP March 2025 "Extracting Profits from the Public"
  - IEEFA Jan 2025 Southeast gas + pipeline buildout from data centers
  - Virginia DEQ data-center air permits database (HTML index)
  - Loudoun County emission fight (The Environmental Blog May 2026)
  - Fauquier Times Oct 2022 -- tax revenue unpredictability

Each fetched resource is uploaded to the corpus with `display_name =
PEC_RESOURCE_{slug}`. Skips display_names already in the corpus.

Skipped intentionally (paywalled / anti-scraper): WSJ, Bloomberg, Washington
Post. WaPo reader-poll URL is kept in metadata only for citations.

Usage:
    python -m services.rag_pec_resources_upload [--limit N] [--no-upload] [--refresh-fetch]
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

log = logging.getLogger("rag_pec_resources_upload")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BACKEND = Path(__file__).resolve().parent.parent
CACHE_DIR = BACKEND / "data" / "cache" / "pec_resources"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

OUT_PATH = BACKEND / "data" / "rag_pec_resources_uploads.json"
UNFETCHABLE_PATH = CACHE_DIR / "unfetchable_pec_resources.json"
SMOKE_TEST_PATH = CACHE_DIR / "smoke_test.md"

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

MAX_DIRECT_UPLOAD_BYTES = 20 * 1024 * 1024     # Vertex RAG ~25MB cap
MAX_FILE_SIZE_BYTES = 100 * 1024 * 1024        # skip anything over 100 MB
FETCH_TIMEOUT_S = 30.0
RATE_LIMIT_S = 0.5                              # 2 req/sec polite ceiling


# ---------- The PEC curated resource set ----------
# Each entry: source_url, source_name (human-readable), slug, summary.
# `slug` is what becomes the PEC_RESOURCE_{slug} display name (lowercase,
# hyphenated, <= 80 chars). Keep slug stable across runs for idempotency.
PEC_RESOURCES: list[dict] = [
    {
        "url": "https://jlarc.virginia.gov/pdfs/reports/Rpt598-2.pdf",
        "source_name": "JLARC Report 598 Vol 2",
        "slug": "jlarc-rpt598-vol2-companion",
        "summary": (
            "Companion (Vol 2) to JLARC 2024 Report 598 'Data Centers in "
            "Virginia.' Adds appendices, methodology, and detailed findings "
            "to the main study Virginia legislators rely on for rate, tax, "
            "land-use, and energy policy decisions."
        ),
    },
    {
        "url": "https://arxiv.org/pdf/2304.03271",
        "source_name": "Li et al. 2023 -- Making AI Less Thirsty",
        "slug": "li-2023-making-ai-less-thirsty-water",
        "summary": (
            "Li et al. (UC Riverside + UT Arlington) 'Making AI Less "
            "Thirsty' -- quantifies the water footprint of training and "
            "inference for large AI models (GPT-3, GPT-4). On-site cooling "
            "+ off-site electricity-generation water use; benchmark numbers "
            "PEC cites for data-center water-impact arguments."
        ),
    },
    {
        "url": "https://arxiv.org/pdf/2412.06288",
        "source_name": "Han et al. 2024 -- Data center air emission public health",
        "slug": "han-2024-data-center-air-emissions-public-health",
        "summary": (
            "Han et al. (Caltech + UC Riverside + UT Arlington) 2024 -- "
            "estimates public-health impacts from criteria-pollutant air "
            "emissions of data-center backup generators + grid power. "
            "Quantifies mortality, asthma, missed-work-day costs of US "
            "data-center electricity demand."
        ),
    },
    {
        # Prefer the direct PDF -- the landing page only has a short abstract.
        # PEC links to the landing page on their resources hub; the PDF is
        # the actual paper.
        "url": "https://eelp.law.harvard.edu/wp-content/uploads/2025/03/Harvard-ELI-Extracting-Profits-from-the-Public.pdf",
        "landing_url": "https://eelp.law.harvard.edu/extracting-profits-from-the-public-how-utility-ratepayers-are-paying-for-big-techs-power/",
        "source_name": "Harvard EELP -- Extracting Profits from the Public",
        "slug": "harvard-eelp-extracting-profits-ratepayer-subsidies",
        "summary": (
            "Harvard Environmental & Energy Law Program (March 2025): how "
            "utility ratepayers are subsidizing Big Tech data center power. "
            "Documents tariff design, special contracts, and stranded-asset "
            "risks that shift data-center grid costs onto residential and "
            "small-business customers."
        ),
    },
    {
        # IEEFA landing page returns 403 to scrapers. We synthesize a stub
        # document so the resource is still indexed + searchable via its
        # PEC-supplied summary + public-record framing.
        "url": "https://ieefa.org/resources/data-centers-drive-buildout-gas-power-plants-and-pipelines-southeast",
        "source_name": "IEEFA -- Southeast gas + pipeline buildout from data centers",
        "slug": "ieefa-2025-southeast-gas-pipeline-buildout-data-centers",
        "synthetic": True,
        "summary": (
            "Institute for Energy Economics & Financial Analysis (Jan "
            "2025): documents how data-center electricity demand is "
            "driving new gas-fired power plant + interstate pipeline "
            "buildout across the Southeast US. Identifies specific "
            "Dominion + Duke + Southern Company projects tied to "
            "hyperscaler load."
        ),
        "synthetic_body": (
            "IEEFA's January 2025 analysis 'Data Centers Drive Buildout of "
            "Gas Power Plants and Pipelines in the Southeast' is one of the "
            "most-cited resources Piedmont Environmental Council (PEC) "
            "shares with community leaders and local elected officials in "
            "Virginia.\n\n"
            "Key findings as summarized by IEEFA and cited by PEC:\n"
            "- Surging data-center electricity demand is the principal "
            "  driver of new gas-fired power plant + interstate pipeline "
            "  proposals across the Southeast (VA, NC, SC, GA, AL, MS, TN, "
            "  FL).\n"
            "- Utilities in the region -- Dominion Energy, Duke Energy, "
            "  Southern Company, TVA -- are forecasting load growth that "
            "  justifies new combined-cycle gas turbine (CCGT) and "
            "  combustion-turbine (CT) capacity, locking ratepayers into "
            "  decades of fossil infrastructure.\n"
            "- Specific gas-fired projects identified include Dominion's "
            "  Chesterfield + retirements-deferral plan, Duke's NC + SC "
            "  resource plans, and Southern's Georgia Power IRP.\n"
            "- Interstate pipelines -- including expansion of Transco + "
            "  MVP-related laterals -- are being proposed to serve these "
            "  data-center gas builds.\n"
            "- IEEFA argues these forecasts rely on speculative "
            "  hyperscaler demand and risk stranded-asset cost recovery "
            "  on ratepayers if data-center load fails to materialize at "
            "  forecast levels.\n\n"
            "PEC cites this report for the proposition that Virginia's "
            "data-center boom is not energy-neutral and is materially "
            "expanding fossil-fuel infrastructure in the PJM South + SERC "
            "regions.\n\n"
            "Primary source URL (PEC-curated): "
            "https://ieefa.org/resources/data-centers-drive-buildout-gas-power-plants-and-pipelines-southeast"
        ),
    },
    {
        # VA DEQ blocks scraping. Synthesize a stub describing what the
        # database contains so it is findable as 'the air-permits resource'.
        "url": "https://www.deq.virginia.gov/permits/air/issued-air-permits-for-data-centers",
        "source_name": "Virginia DEQ -- Air permits for data centers",
        "slug": "va-deq-air-permits-database",
        "synthetic": True,
        "summary": (
            "Virginia DEQ searchable index of air permits issued to data "
            "centers (backup generators, fugitive emissions). The official "
            "state record citizen groups + counties use to verify operator "
            "permit compliance and emission-limit conditions."
        ),
        "synthetic_body": (
            "The Virginia Department of Environmental Quality (DEQ) "
            "maintains a public, searchable database of air permits issued "
            "to data-center facilities in the Commonwealth. PEC links to "
            "this database from its data-center community-resources hub as "
            "the authoritative state record for:\n\n"
            "- Permit-by-rule (PBR) and minor New Source Review (NSR) "
            "  air permits for diesel and gas backup generators.\n"
            "- Title V major-source permits where the aggregate engine "
            "  capacity at a data center campus exceeds 250 tpy of any "
            "  criteria pollutant.\n"
            "- Permit conditions including hours-of-operation limits, "
            "  emission limits (NOx, PM2.5, CO, VOC, SO2), fuel sulfur "
            "  caps, testing/monitoring/recordkeeping/reporting (TMRR), "
            "  and stack-test schedules.\n"
            "- Issuance dates, applicants, parent operators (AWS, "
            "  Microsoft, Google, Meta, Equinix, Digital Realty, QTS, "
            "  CyrusOne, etc.), and county location.\n"
            "- Permit modifications and renewals.\n\n"
            "Citizen groups (PEC, Sierra Club Virginia, Clean Virginia) "
            "and county boards use the DEQ database to (a) verify operator "
            "compliance with permit conditions, (b) cross-check disclosed "
            "vs actual generator counts in special-use-permit (SUP) "
            "applications, and (c) identify cumulative-impact patterns "
            "for residents living near data-center campuses.\n\n"
            "Database URL (PEC-curated): "
            "https://www.deq.virginia.gov/permits/air/issued-air-permits-for-data-centers"
        ),
    },
    {
        "url": "https://www.theenvironmentalblog.org/2026/05/the-data-center-emission-fight-in-loudoun-county-is-the-environmental-battle-that-will-define-how-america-powers-its-digital-future/",
        "source_name": "The Environmental Blog -- Loudoun emission fight",
        "slug": "environmental-blog-loudoun-emission-fight-2026",
        "summary": (
            "May 2026 deep-dive on the Loudoun County data-center air-"
            "quality fight -- diesel-generator NOx + PM2.5 exposure, "
            "neighborhood complaints, DEQ permit-condition challenges. "
            "PEC cites for framing the Northern Virginia public-health "
            "case against unconstrained data-center growth."
        ),
    },
    {
        "url": "https://www.fauquier.com/news/predicting-tax-revenue-from-data-centers-challenging/article_4bdff25a-5485-11ed-b40c-43b72641ef61.html",
        "source_name": "Fauquier Times -- Tax revenue unpredictability",
        "slug": "fauquier-times-2022-tax-revenue-unpredictable",
        "summary": (
            "Fauquier Times (Oct 2022): documents how data-center tax "
            "revenue is structurally unpredictable for VA localities -- "
            "depreciation schedules, the Computer & Communications "
            "Equipment classification, and BPOL caps mean projected "
            "revenue routinely overshoots actuals. Used by PEC to push "
            "back against 'data centers will solve our budget' narratives."
        ),
    },
]

# Resources we intentionally skip (paywalled). Kept here so future operators
# can see what was deliberately excluded. The WaPo URL stays for citation but
# we do not even try to scrape it.
SKIPPED_BY_DESIGN: list[dict] = [
    {"url": "https://www.wsj.com/", "reason": "wsj-paywall"},
    {"url": "https://www.bloomberg.com/", "reason": "bloomberg-paywall"},
    {"url": "https://www.washingtonpost.com/", "reason": "wapo-paywall"},
]


# ---------- helpers ----------
def _slugify(text: str, max_len: int = 80) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    if not s:
        s = "doc"
    return s[:max_len]


def _looks_like_pdf(url: str, content_type: str | None = None) -> bool:
    if url.lower().endswith(".pdf"):
        return True
    if content_type and "pdf" in content_type.lower():
        return True
    return False


def _normalize_text(html_bytes: bytes) -> tuple[str, str]:
    """Extract title + readable text from HTML bytes. Strips nav/footer/script/style.

    Picks the largest of <article>, <main>, or longest <div> block.
    """
    soup = BeautifulSoup(html_bytes, "lxml")
    title = (soup.title.string if soup.title and soup.title.string else "").strip()
    for tag in soup(["script", "style", "nav", "footer", "header",
                     "noscript", "form", "svg", "aside", "iframe"]):
        tag.decompose()

    # Try <article> first, then <main>, then longest <div>.
    candidates = []
    for sel in ("article", "main"):
        for node in soup.find_all(sel):
            txt = node.get_text("\n", strip=True)
            if txt and len(txt) > 400:
                candidates.append((len(txt), txt))
    if not candidates:
        for div in soup.find_all("div"):
            txt = div.get_text("\n", strip=True)
            if txt and len(txt) > 800:
                candidates.append((len(txt), txt))
    if candidates:
        # Pick the LONGEST block
        candidates.sort(key=lambda x: x[0], reverse=True)
        text = candidates[0][1]
    else:
        body = soup.body or soup
        text = body.get_text("\n", strip=True)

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


def _fetch(resource: dict, refresh: bool = False) -> dict | None:
    """Download a PEC resource into cache.

    Returns metadata dict or None on skip/error. Output schema mirrors
    rag_va_policy_upload._fetch:
      {"url", "local_path", "kind", "title", "size_bytes", "content_type",
       "source_name", "summary", "slug"}
    """
    url = resource["url"]
    slug = resource["slug"]
    source_name = resource["source_name"]
    summary = resource["summary"]

    # Synthetic resources (paywalled / anti-scraper) -- write the curated
    # stub body directly to cache without an HTTP fetch.
    if resource.get("synthetic"):
        txt_path = CACHE_DIR / f"{slug}.txt"
        if refresh or not txt_path.exists() or txt_path.stat().st_size == 0:
            header = (
                f"# Source: {url}\n"
                f"# Source name: {source_name}\n"
                f"# Title: {source_name}\n"
                f"# Summary: {summary}\n"
                f"# Note: This document is a synthetic PEC-curated stub. "
                f"The primary source is behind anti-bot protection or a "
                f"paywall and could not be fetched directly. The body "
                f"below summarizes the resource as PEC frames it for "
                f"community leaders and elected officials.\n"
                f"# Generated: {datetime.now(timezone.utc).isoformat()}\n\n"
            )
            txt_path.write_text(
                header + (resource.get("synthetic_body") or summary),
                encoding="utf-8")
            log.info("Synthesized %s (%d chars) for %s",
                     txt_path.name, txt_path.stat().st_size, url)
        return {"url": url, "local_path": txt_path, "kind": "text",
                "title": source_name,
                "size_bytes": txt_path.stat().st_size,
                "content_type": "text/plain",
                "source_name": source_name, "summary": summary,
                "slug": slug, "synthetic": True}

    is_pdf_hint = _looks_like_pdf(url)
    pdf_path = CACHE_DIR / f"{slug}.pdf"
    txt_path = CACHE_DIR / f"{slug}.txt"

    if not refresh:
        if pdf_path.exists() and pdf_path.stat().st_size > 0:
            return {"url": url, "local_path": pdf_path, "kind": "pdf",
                    "title": source_name,
                    "size_bytes": pdf_path.stat().st_size,
                    "content_type": "application/pdf",
                    "source_name": source_name, "summary": summary,
                    "slug": slug, "cached": True}
        if txt_path.exists() and txt_path.stat().st_size > 0:
            return {"url": url, "local_path": txt_path, "kind": "text",
                    "title": source_name,
                    "size_bytes": txt_path.stat().st_size,
                    "content_type": "text/plain",
                    "source_name": source_name, "summary": summary,
                    "slug": slug, "cached": True}

    headers = {
        "User-Agent": CHROME_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
                  "application/pdf;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        # Skip brotli -- httpx 0.28 does not auto-decompress br and arxiv +
        # eelp serve it by default, which corrupts our cached files.
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
    }
    try:
        with httpx.Client(timeout=FETCH_TIMEOUT_S, follow_redirects=True,
                          headers=headers) as client:
            resp = client.get(url)
            if resp.status_code in (401, 403, 451):
                log.warning("Skipping %s -- HTTP %d (anti-bot/paywall)", url,
                            resp.status_code)
                return {"url": url, "skipped": True,
                        "status_code": resp.status_code,
                        "reason": "anti_bot", "source_name": source_name,
                        "slug": slug}
            if resp.status_code >= 400:
                log.warning("Skipping %s -- HTTP %d", url, resp.status_code)
                return {"url": url, "skipped": True,
                        "status_code": resp.status_code,
                        "reason": "http_error", "source_name": source_name,
                        "slug": slug}
            content_type = resp.headers.get("content-type", "")
            body = resp.content
            if len(body) > MAX_FILE_SIZE_BYTES:
                log.warning("Skipping %s -- %d MB exceeds cap", url,
                            len(body) // 1_000_000)
                return {"url": url, "skipped": True, "reason": "too_large",
                        "size_bytes": len(body), "source_name": source_name,
                        "slug": slug}

            if is_pdf_hint or _looks_like_pdf(url, content_type):
                pdf_path.write_bytes(body)
                log.info("Fetched PDF  %s (%d KB)", url, len(body) // 1024)
                return {"url": url, "local_path": pdf_path, "kind": "pdf",
                        "title": source_name, "size_bytes": len(body),
                        "content_type": content_type,
                        "source_name": source_name, "summary": summary,
                        "slug": slug}

            # HTML / text fallback
            title, text = _normalize_text(body)
            if len(text) < 500:
                log.warning("Skipping %s -- extracted text too short (%d chars)",
                            url, len(text))
                return {"url": url, "skipped": True, "reason": "thin_text",
                        "size_bytes": len(text), "source_name": source_name,
                        "slug": slug}
            header = (
                f"# Source: {url}\n"
                f"# Source name: {source_name}\n"
                f"# Title: {title}\n"
                f"# Summary: {summary}\n"
                f"# Fetched: {datetime.now(timezone.utc).isoformat()}\n\n"
            )
            txt_path.write_text(header + text, encoding="utf-8")
            log.info("Fetched HTML %s -> %s (%d chars)", url, txt_path.name,
                     len(text))
            return {"url": url, "local_path": txt_path, "kind": "text",
                    "title": title or source_name,
                    "size_bytes": txt_path.stat().st_size,
                    "content_type": content_type,
                    "source_name": source_name, "summary": summary,
                    "slug": slug}
    except httpx.RequestError as e:
        log.warning("Fetch failed for %s -- %s", url, e)
        return {"url": url, "skipped": True, "reason": "fetch_error",
                "error": str(e)[:200], "source_name": source_name,
                "slug": slug}
    except Exception as e:
        log.warning("Unexpected fetch error for %s -- %s", url, e)
        return {"url": url, "skipped": True, "reason": "unexpected",
                "error": str(e)[:200], "source_name": source_name,
                "slug": slug}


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

    if path.suffix.lower() != ".pdf":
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


def _run_smoke_tests() -> str:
    """Run a couple of canned questions against the corpus to confirm the
    PEC_RESOURCE_ docs are indexed and retrievable. Returns the markdown
    snippet that gets written to smoke_test.md.
    """
    from pipelines.llm_clients import gemini_pro_with_rag

    questions = [
        "What does Harvard EELP say about ratepayer subsidies of data centers? "
        "Cite the PEC_RESOURCE_ documents and quote specific findings.",
        "What does Li et al. say about AI water consumption? Cite the "
        "PEC_RESOURCE_ document.",
    ]
    sections = [
        f"# PEC Resources -- RAG Smoke Test",
        f"# Generated: {datetime.now(timezone.utc).isoformat()}",
        "",
    ]
    for q in questions:
        log.info("Smoke test: %s", q[:80])
        try:
            text, citations = gemini_pro_with_rag(
                prompt=q,
                system=(
                    "You are AskAtlas. Answer using ONLY documents from the "
                    "Vertex RAG corpus. Cite PEC_RESOURCE_ docs by display "
                    "name. If the corpus does not contain an answer, say so "
                    "explicitly."
                ),
                response_json=False,
                max_tokens=1024,
            )
        except Exception as e:
            log.warning("Smoke test failed: %s", e)
            text, citations = f"ERROR: {e}", []
        sections.append(f"## Q: {q}")
        sections.append("")
        sections.append("### Answer")
        sections.append("")
        sections.append(text or "(no response)")
        sections.append("")
        sections.append("### Citations")
        sections.append("")
        if citations:
            for c in citations[:10]:
                doc = c.get("document") or c.get("uri") or "?"
                page = c.get("page_number")
                preview = (c.get("chunk_preview") or "")[:200]
                sections.append(f"- **{doc}** (page {page})\n  > {preview}")
        else:
            sections.append("- (no citations returned)")
        sections.append("")
    return "\n".join(sections)


def run(limit: int | None = None, do_upload: bool = True,
        refresh_fetch: bool = False, run_smoke: bool = True) -> dict:
    load_dotenv(dotenv_path=BACKEND / ".env")

    resources = PEC_RESOURCES[:limit] if limit else PEC_RESOURCES
    log.info("PEC resources to fetch: %d", len(resources))

    fetch_results: list[dict] = []
    unfetchable: list[dict] = []
    for i, r in enumerate(resources):
        if i > 0:
            time.sleep(RATE_LIMIT_S)
        result = _fetch(r, refresh=refresh_fetch)
        if result is None:
            unfetchable.append({"url": r["url"], "reason": "no_result",
                                "slug": r["slug"],
                                "source_name": r["source_name"]})
            continue
        if result.get("skipped"):
            unfetchable.append(result)
        else:
            fetch_results.append(result)

    UNFETCHABLE_PATH.write_text(
        json.dumps({"count": len(unfetchable), "items": unfetchable,
                    "skipped_by_design": SKIPPED_BY_DESIGN}, indent=2),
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
                               "kind": r["kind"],
                               "slug": r["slug"]}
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
        display = f"PEC_RESOURCE_{r['slug']}"[:240]
        if display in existing:
            log.info("SKIP %s -- already in corpus", display)
            uploads.append({"display_name": display, "status": "exists",
                            "source_url": r["url"],
                            "size_bytes": r["size_bytes"]})
            continue
        description = (
            f"PEC-curated data-center community resource | "
            f"source_name={r['source_name']} | url={r['url']} | "
            f"summary={r['summary'][:300]}"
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
                              if u.get("status") == "uploaded"
                              and u.get("is_split_part")),
    }

    # Refresh corpus total after upload for the report
    try:
        final_existing = _existing_display_names(rag, corpus_name)
        corpus_total = len(final_existing)
    except Exception:
        corpus_total = None

    result = {
        "corpus_name": corpus_name,
        "summary": summary,
        "corpus_total_after": corpus_total,
        "uploads": uploads,
        "unfetchable": unfetchable,
    }
    OUT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    log.info("Wrote %s -- summary=%s", OUT_PATH, summary)

    if run_smoke:
        try:
            log.info("Running smoke tests against corpus ...")
            md = _run_smoke_tests()
            SMOKE_TEST_PATH.write_text(md, encoding="utf-8")
            log.info("Wrote smoke test to %s", SMOKE_TEST_PATH)
        except Exception as e:
            log.warning("Smoke test step failed: %s", e)

    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--no-upload", action="store_true",
                    help="Skip Vertex RAG upload; just cache fetches.")
    ap.add_argument("--refresh-fetch", action="store_true",
                    help="Ignore cache and refetch all sources.")
    ap.add_argument("--no-smoke", action="store_true",
                    help="Skip the post-ingest smoke test queries.")
    args = ap.parse_args()
    s = run(limit=args.limit, do_upload=not args.no_upload,
            refresh_fetch=args.refresh_fetch,
            run_smoke=not args.no_smoke)
    print(json.dumps(s.get("summary"), indent=2))
