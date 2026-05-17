"""Upload Prince William County evidence to the Vertex RAG corpus.

Uploads three categories:
1. Granicus/PWCVA.gov PDFs from data/cache/granicus_pwc/
2. Re-attributed transcripts (meetings 52, 53, 58) as .txt files w/
   display_name prefix PWC_
3. A metadata JSON sidecar for each uploaded file

Output:
    backend/data/rag_pwc_uploads.json  -- record of uploaded display_names + Vertex file IDs

Usage:
    python -m services.rag_pwc_upload
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from pathlib import Path

from dotenv import load_dotenv

log = logging.getLogger("rag_pwc_upload")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BACKEND_DIR = Path(__file__).resolve().parent.parent
GRANICUS_DIR = BACKEND_DIR / "data" / "cache" / "granicus_pwc"
TRANSCRIPTS_OUT = BACKEND_DIR / "data" / "cache" / "pwc_transcripts"
RAG_UPLOAD_LEDGER = BACKEND_DIR / "data" / "rag_pwc_uploads.json"
SQLITE_PATH = BACKEND_DIR / "data" / "atlas.sqlite"

PWC_MEETING_IDS = [52, 53, 58]
TARGET_FACILITY_ID = 82

DISPLAY_PREFIX = "PWC_"


def vertex_init():
    import vertexai
    project = os.getenv("GCP_PROJECT_ID")
    region = os.getenv("GCP_REGION", "us-central1")
    if not project:
        raise RuntimeError("GCP_PROJECT_ID env var missing.")
    vertexai.init(project=project, location=region)
    return project, region


def get_corpus():
    """Return the existing corpus referenced in VERTEX_RAG_CORPUS env var."""
    from vertexai import rag
    corpus_name = os.getenv("VERTEX_RAG_CORPUS")
    if not corpus_name:
        raise RuntimeError("VERTEX_RAG_CORPUS env var missing.")

    # Try direct fetch first
    try:
        return rag.get_corpus(name=corpus_name)
    except Exception as e:
        log.warning("rag.get_corpus failed (%s), falling back to list scan", e)

    for c in rag.list_corpora():
        if c.name == corpus_name:
            return c
    raise RuntimeError(f"Corpus {corpus_name} not found.")


def existing_display_names(corpus) -> set[str]:
    from vertexai import rag
    names: set[str] = set()
    try:
        for f in rag.list_files(corpus_name=corpus.name):
            names.add(f.display_name)
    except Exception as e:
        log.warning("list_files failed: %s", e)
    return names


def _safe_relpath(p: Path) -> str:
    try:
        return str(p.relative_to(BACKEND_DIR))
    except ValueError:
        return str(p)


def upload_one(corpus, file_path: Path, display_name: str, description: str) -> dict:
    """Upload a single file to the Vertex RAG corpus, return upload record."""
    from vertexai import rag
    log.info("UPLOAD %s (%d KB)", display_name, file_path.stat().st_size // 1024)
    try:
        result = rag.upload_file(
            corpus_name=corpus.name,
            path=str(file_path),
            display_name=display_name,
            description=description,
        )
        # result is a RagFile object w/ name attribute
        return {
            "display_name": display_name,
            "rag_file_name": getattr(result, "name", None),
            "source_path": _safe_relpath(file_path),
            "description": description,
            "uploaded_at": int(time.time()),
            "status": "uploaded",
        }
    except Exception as e:
        msg = str(e)[:300]
        log.warning("  FAIL: %s", msg)
        return {
            "display_name": display_name,
            "rag_file_name": None,
            "source_path": _safe_relpath(file_path),
            "description": description,
            "uploaded_at": int(time.time()),
            "status": "failed",
            "error": msg,
        }


def collect_granicus_pdfs() -> list[dict]:
    """Walk the granicus_pwc cache and prep upload records."""
    index_path = GRANICUS_DIR / "index.json"
    if not index_path.exists():
        log.warning("No granicus_pwc/index.json; skipping PDFs")
        return []
    index = json.loads(index_path.read_text(encoding="utf-8"))
    out = []
    for doc in index.get("documents", []):
        local = GRANICUS_DIR / doc["slug"]
        if not local.exists():
            continue
        # Display name: PWC_ prefix + cleaned slug stem (max 100 chars)
        stem = local.stem
        display = f"{DISPLAY_PREFIX}{stem}"[:120]
        description = (
            f"Prince William County public record — {doc.get('filename', stem)}. "
            f"Source: {doc.get('url')}. Topic: PW Digital Gateway CPA / data center zoning."
        )
        out.append({
            "path": local,
            "display_name": display,
            "description": description,
            "metadata": {
                "source_url": doc.get("url"),
                "filename": doc.get("filename"),
                "anchor_text": doc.get("anchor_text"),
                "relevance_score": doc.get("score"),
                "category": "pwc_granicus",
                "facility_id": TARGET_FACILITY_ID,
                "county": "Prince William",
            },
        })
    return out


def collect_transcripts(out_dir: Path) -> list[dict]:
    """Write the re-attributed transcripts to disk as .txt and prep upload records."""
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        f"""SELECT id, title, meeting_date, youtube_url, transcript_text
            FROM meetings
            WHERE id IN ({','.join('?' * len(PWC_MEETING_IDS))})""",
        PWC_MEETING_IDS,
    ).fetchall()
    conn.close()

    out = []
    for r in rows:
        # Title sanitized into filename
        safe_title = "".join(c for c in r["title"] if c.isalnum() or c in " _-.")[:80].strip().replace(" ", "_")
        display = f"{DISPLAY_PREFIX}transcript_{r['id']}_{safe_title}"[:120]
        tx_path = out_dir / f"{display}.txt"

        # Prepend a small metadata header in the txt body so it stays
        # discoverable in chunk-only retrieval (RAG drops file-level metadata).
        header = (
            f"# Meeting Transcript - Prince William County\n"
            f"# Title: {r['title']}\n"
            f"# Meeting ID: {r['id']}\n"
            f"# Date: {r['meeting_date']}\n"
            f"# YouTube: {r['youtube_url']}\n"
            f"# Facility: AWS Manassas Tract South / PW Digital Gateway\n"
            f"# Facility ID: {TARGET_FACILITY_ID}\n"
            f"# County: Prince William, Virginia\n"
            f"\n---\n\n"
        )
        tx_path.write_text(header + (r["transcript_text"] or ""), encoding="utf-8")

        out.append({
            "path": tx_path,
            "display_name": display,
            "description": (
                f"Re-attributed PWC meeting transcript — '{r['title']}' "
                f"(meeting_id={r['id']}, date={r['meeting_date']}, "
                f"youtube={r['youtube_url']}). Facility: AWS Manassas Tract South "
                f"(PW Digital Gateway South), facility_id={TARGET_FACILITY_ID}."
            ),
            "metadata": {
                "source_url": r["youtube_url"],
                "meeting_id": r["id"],
                "title": r["title"],
                "meeting_date": r["meeting_date"],
                "category": "pwc_transcript",
                "facility_id": TARGET_FACILITY_ID,
                "county": "Prince William",
            },
        })
    return out


def run() -> dict:
    load_dotenv()
    vertex_init()
    corpus = get_corpus()
    log.info("Corpus: %s", corpus.name)

    existing = existing_display_names(corpus)
    log.info("Existing display_names in corpus: %d", len(existing))

    pdf_records = collect_granicus_pdfs()
    log.info("PWC PDFs to upload: %d", len(pdf_records))
    tx_records = collect_transcripts(TRANSCRIPTS_OUT)
    log.info("PWC transcripts to upload: %d (saved in %s)", len(tx_records), TRANSCRIPTS_OUT)

    upload_log = []
    for item in pdf_records + tx_records:
        if item["display_name"] in existing:
            log.info("EXISTS %s", item["display_name"])
            upload_log.append({
                "display_name": item["display_name"],
                "rag_file_name": None,
                "source_path": _safe_relpath(item["path"]),
                "description": item["description"],
                "metadata": item["metadata"],
                "uploaded_at": int(time.time()),
                "status": "skipped_existing",
            })
            continue

        rec = upload_one(corpus, item["path"], item["display_name"], item["description"])
        rec["metadata"] = item["metadata"]
        upload_log.append(rec)
        # Be polite to Vertex
        time.sleep(0.5)

    result = {
        "corpus_name": corpus.name,
        "uploaded_at": int(time.time()),
        "uploads": upload_log,
        "counts": {
            "uploaded": sum(1 for r in upload_log if r["status"] == "uploaded"),
            "skipped_existing": sum(1 for r in upload_log if r["status"] == "skipped_existing"),
            "failed": sum(1 for r in upload_log if r["status"] == "failed"),
        },
    }
    RAG_UPLOAD_LEDGER.write_text(json.dumps(result, indent=2), encoding="utf-8")
    log.info("Wrote ledger: %s", RAG_UPLOAD_LEDGER)
    log.info("Counts: %s", result["counts"])
    return result


if __name__ == "__main__":
    run()
