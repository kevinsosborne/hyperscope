"""Loudoun County BOS / Planning Commission Granicus PDF scraper.

Pulls agenda packets + staff reports + ordinance attachments from
loudoun.granicus.com archive view pages, keyword-filters to data-center-
related items, and downloads top PDFs to
`backend/data/cache/granicus_loudoun/`.

Granicus URL shape:
  ViewPublisher.php?view_id=N        — index of meetings (HTML table)
  AgendaViewer.php?view_id=N&clip_id=K  — per-meeting agenda w/ doc links
  MetaViewer.php?view_id=N&clip_id=K&meta_id=M  — actual PDF (Content-Type:application/pdf)

We crawl multiple archive views (one per recent calendar year) so we
capture the data center zoning ordinance lifecycle that ran 2022-2026
(Belmont Innovation Campus, AVA12 PEC challenges, March 2025 by-right
sunset, etc.).

Run:
    python -m services.granicus_loudoun_scraper
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("granicus_loudoun_scraper")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BASE = "https://loudoun.granicus.com"
USER_AGENT = "Mozilla/5.0 (Hyperscope/0.1; +https://hyperscope.dev) granicus_loudoun_scraper"

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache" / "granicus_loudoun"

# Year -> view_id (Loudoun's per-year archives, verified via HTTP probe May 2026).
# We bias toward 2022+ because that's when Loudoun's data-center ordinance work began.
DEFAULT_VIEW_IDS = [
    92,  # 2026 Archive
    90,  # 2025 Archive
    89,  # 2024 Archive
    88,  # 2023 Archive
    86,  # 2022 Archive
]

# Keywords that mark an agenda or document as data-center-relevant.
# Hit any one of these and we keep the item.
KEYWORDS = [
    "data center", "datacenter", "data-center",
    "zoning ordinance", "zoning amendment", "ZOAM",
    "special exception", "SPEX",
    "overlay", "Cluster", "PD-IP", "PD-OP",
    "comprehensive plan", "small area plan",
    "AVA", "ASH", "ACC", "Belmont", "Innovation Campus",
    "Ashburn", "Sterling", "Dulles",
    "substation", "transmission",
    "ZMAP", "ZMOD", "ZCPA", "LEGI",
    "SDC ", "QTS", "Iron Mountain",
    "AWS", "Amazon Data", "Google Data", "Microsoft Data",
    "Digital Realty", "Equinix", "CloudHQ",
    "Cluster 14", "Cluster 15", "Cluster 16",
]
# Compile case-insensitive
KW_RE = re.compile("|".join(re.escape(k) for k in KEYWORDS), re.IGNORECASE)


def _http_get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _http_get_text(url: str, timeout: int = 30) -> str:
    return _http_get(url, timeout=timeout).decode("utf-8", errors="ignore")


def fetch_clip_index(view_id: int) -> list[dict]:
    """Return list of clip dicts from a ViewPublisher page.

    Each dict: {clip_id, view_id, date, section, agenda_url, video_url}
    """
    url = f"{BASE}/ViewPublisher.php?view_id={view_id}"
    log.info("Fetching ViewPublisher view_id=%d", view_id)
    body = _http_get_text(url)

    # Each clip row has a date td + a clip_id link. Section name comes from the
    # `headers="Date <Section-Name>"` attribute on the date cell.
    rows = re.findall(
        r'<td[^>]*headers="Date ([^"]+)"[^>]*>([^<]+)</td>.*?clip_id=(\d+)',
        body, re.S,
    )
    clips: list[dict] = []
    seen = set()
    for section, date, clip in rows:
        if clip in seen:
            continue
        seen.add(clip)
        clips.append({
            "view_id": view_id,
            "clip_id": int(clip),
            "section": section.replace("-", " ").strip(),
            "date": date.strip(),
            "agenda_url": f"{BASE}/AgendaViewer.php?view_id={view_id}&clip_id={clip}",
        })
    log.info("  view_id=%d -> %d clips", view_id, len(clips))
    return clips


def fetch_agenda_docs(view_id: int, clip_id: int) -> tuple[str, list[dict]]:
    """Fetch a single agenda page; return (agenda_text_lowered, [doc_links]).

    Each doc dict: {meta_id, label, url}
    """
    url = f"{BASE}/AgendaViewer.php?view_id={view_id}&clip_id={clip_id}"
    body = _http_get_text(url)
    text = re.sub(r"<[^>]+>", " ", body)
    text = re.sub(r"\s+", " ", text)

    # Doc links: <a href="https://loudoun.granicus.com/MetaViewer.php?...meta_id=N">Label</a>
    docs_raw = re.findall(
        r'<a\s+href="(https?://loudoun\.granicus\.com/MetaViewer\.php\?view_id=\d+&clip_id=\d+&meta_id=(\d+))"[^>]*>([^<]+)</a>',
        body,
    )
    docs: list[dict] = []
    seen = set()
    for url_, meta_id, label in docs_raw:
        if meta_id in seen:
            continue
        seen.add(meta_id)
        docs.append({
            "meta_id": int(meta_id),
            "label": label.strip(),
            "url": url_,
        })
    return text, docs


def score_relevance(agenda_text: str, doc_label: str, section: str) -> int:
    """Count keyword hits across section + agenda text + doc label."""
    blob = " ".join([section, doc_label, agenda_text])
    return len(KW_RE.findall(blob))


def download_pdf(url: str, dest: Path, max_bytes: int = 150_000_000) -> int:
    """Download a PDF to dest. Returns size on disk. Skips if already cached.

    Reads the full Content-Length response (never truncates) up to max_bytes
    safety ceiling. PDFs over the ceiling are skipped entirely so we never
    corrupt a partial download (truncation produces invalid PDFs that pypdf
    can't split, causing downstream Vertex RAG upload failures).
    """
    if dest.exists() and dest.stat().st_size > 1024:
        return dest.stat().st_size
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=180) as r:
        ct = (r.headers.get("Content-Type") or "").lower()
        if "pdf" not in ct:
            log.warning("Non-PDF Content-Type=%s url=%s", ct, url)
            return 0
        cl = int(r.headers.get("Content-Length") or 0)
        if cl > max_bytes:
            log.warning("PDF size %d exceeds ceiling %d; SKIPPING (don't truncate)",
                        cl, max_bytes)
            return 0
        data = r.read()  # Full read -- no slice
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest.stat().st_size


def crawl(
    view_ids: list[int] | None = None,
    max_pdfs: int = 15,
    max_agendas: int = 200,
    rate_limit_sec: float = 1.0,
) -> dict:
    """Crawl Granicus, filter, download top PDFs.

    Strategy:
    1. Walk all view_ids, build a flat clip list.
    2. For each clip, fetch agenda + filter by KW_RE on (section + agenda_text + doc labels).
       Keep clips w/ at least one keyword hit.
    3. Rank clips by relevance score (count of KW hits in agenda + best doc).
    4. Download top N PDFs (one PDF per clip — pick the best-labeled doc).
    """
    view_ids = view_ids or DEFAULT_VIEW_IDS
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    # Phase 1: enumerate clips across view_ids
    all_clips: list[dict] = []
    for vid in view_ids:
        try:
            all_clips.extend(fetch_clip_index(vid))
        except Exception as e:
            log.warning("fetch_clip_index(view_id=%d) failed: %s", vid, e)
        time.sleep(rate_limit_sec)

    # Dedup across view_ids (a clip may appear in multiple year archives)
    seen_clips = set()
    uniq_clips: list[dict] = []
    for c in all_clips:
        key = c["clip_id"]
        if key in seen_clips:
            continue
        seen_clips.add(key)
        uniq_clips.append(c)
    log.info("Total unique clips across views: %d", len(uniq_clips))

    # Phase 2: filter agendas. Walk newest-first (clip_id descending = newer).
    uniq_clips.sort(key=lambda c: -c["clip_id"])

    relevant: list[dict] = []
    agendas_scanned = 0
    nomatch_streak = 0

    for c in uniq_clips:
        if agendas_scanned >= max_agendas:
            log.info("Hit max_agendas=%d cap", max_agendas)
            break
        if nomatch_streak >= 200 and not relevant:
            log.info("Early exit: %d agendas w/ no match", nomatch_streak)
            break
        try:
            agenda_text, docs = fetch_agenda_docs(c["view_id"], c["clip_id"])
        except Exception as e:
            log.warning("agenda fetch failed clip=%d: %s", c["clip_id"], e)
            time.sleep(rate_limit_sec)
            continue
        time.sleep(rate_limit_sec)
        agendas_scanned += 1

        # Per-clip relevance score = max(doc score, agenda-text score)
        agenda_score = len(KW_RE.findall(agenda_text))
        section_hits = len(KW_RE.findall(c["section"]))

        relevant_docs = []
        for d in docs:
            doc_score = len(KW_RE.findall(d["label"])) + agenda_score + section_hits
            if doc_score > 0 and KW_RE.search(d["label"] + " " + agenda_text + " " + c["section"]):
                relevant_docs.append({**d, "score": doc_score})

        if not relevant_docs:
            nomatch_streak += 1
            continue
        nomatch_streak = 0

        # Best doc for this clip = highest-scoring labeled doc
        relevant_docs.sort(key=lambda d: -d["score"])
        rel = {
            **c,
            "agenda_score": agenda_score,
            "section_hits": section_hits,
            "best_doc": relevant_docs[0],
            "candidate_docs": relevant_docs[:5],
        }
        relevant.append(rel)
        log.info("MATCH clip=%d %s | %s | top_doc=%s (score=%d)",
                 c["clip_id"], c["date"], c["section"][:40],
                 relevant_docs[0]["label"][:60], relevant_docs[0]["score"])

    # Phase 3: rank clips, download top N PDFs
    relevant.sort(key=lambda c: (-c["best_doc"]["score"], -c["clip_id"]))
    log.info("Relevant clips: %d  (downloading top %d)", len(relevant), max_pdfs)

    downloads: list[dict] = []
    for rel in relevant[:max_pdfs]:
        clip_id = rel["clip_id"]
        doc = rel["best_doc"]
        # Filename: clip_id_metaid_short-label.pdf
        safe_label = re.sub(r"[^A-Za-z0-9_-]+", "_", doc["label"])[:80].strip("_")
        fname = f"{clip_id}_{doc['meta_id']}_{safe_label}.pdf"
        dest = CACHE_DIR / fname
        try:
            size = download_pdf(doc["url"], dest)
            if size <= 0:
                continue
            rec = {
                "clip_id": clip_id,
                "view_id": rel["view_id"],
                "meta_id": doc["meta_id"],
                "date": rel["date"],
                "section": rel["section"],
                "doc_label": doc["label"],
                "pdf_url": doc["url"],
                "agenda_url": rel["agenda_url"],
                "local_path": str(dest.relative_to(CACHE_DIR.parent.parent.parent)).replace("\\", "/"),
                "filename": fname,
                "size_bytes": size,
                "relevance_score": doc["score"],
            }
            downloads.append(rec)
            log.info("DL    %s (%d KB)", fname, size // 1024)
        except Exception as e:
            log.warning("download failed clip=%d: %s", clip_id, e)
        time.sleep(rate_limit_sec)

    # Write index.json
    index = {
        "source": "loudoun.granicus.com",
        "view_ids_crawled": view_ids,
        "clips_total": len(uniq_clips),
        "agendas_scanned": agendas_scanned,
        "relevant_clips_total": len(relevant),
        "pdfs_downloaded": len(downloads),
        "downloads": downloads,
        "all_relevant": [
            {k: v for k, v in r.items() if k != "candidate_docs"} for r in relevant
        ],
    }
    idx_path = CACHE_DIR / "index.json"
    idx_path.write_text(json.dumps(index, indent=2), encoding="utf-8")
    log.info("Wrote %s", idx_path)
    return index


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-pdfs", type=int, default=15)
    ap.add_argument("--max-agendas", type=int, default=200)
    ap.add_argument("--rate", type=float, default=1.0)
    ap.add_argument("--view-ids", type=str, default=None,
                    help="Comma-separated override (e.g. '92,90'); default = 2022-2026 archives")
    args = ap.parse_args()
    vids = [int(v) for v in args.view_ids.split(",")] if args.view_ids else None
    stats = crawl(view_ids=vids, max_pdfs=args.max_pdfs,
                  max_agendas=args.max_agendas, rate_limit_sec=args.rate)
    print(json.dumps({k: v for k, v in stats.items() if k != "downloads" and k != "all_relevant"}, indent=2))
