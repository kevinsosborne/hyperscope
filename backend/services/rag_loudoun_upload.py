"""Upload Loudoun-specific evidence to the Vertex RAG Engine corpus.

Uploads:
- All PDFs from `data/cache/granicus_loudoun/*.pdf` (BOS + Planning Commission
  staff reports, ordinance attachments) -- prefix display_name with "LOUDOUN_".
- Belmont Innovation Campus transcript (meeting id 39 -> facility 33) as .txt.
- PEC Virtual Community Meeting transcript (meeting id 38 -> facility 49) as .txt.

After upload, writes resource names + display_names to
`data/rag_loudoun_uploads.json` so the /county/{slug}/sentiment endpoint
can filter or surface them.

Usage:
    python -m services.rag_loudoun_upload [--limit N] [--include-transcripts]
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv

from services.cache import get_conn

log = logging.getLogger("rag_loudoun_upload")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BACKEND = Path(__file__).resolve().parent.parent
PDF_DIR = BACKEND / "data" / "cache" / "granicus_loudoun"
OUT_PATH = BACKEND / "data" / "rag_loudoun_uploads.json"

# Loudoun-specific transcripts to upload as text sources.
# (meeting_id, expected facility_id, descriptor)
LOUDOUN_TRANSCRIPT_MEETINGS = [
    (39, 33, "Belmont Innovation Campus Public Hearing"),
    (38, 49, "PEC Virtual Community Meeting on Data Centers + Energy Infrastructure in Loudoun"),
]


def _vertex_rag():
    """Return (vertexai, rag) modules; init vertexai if needed."""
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


# Vertex RAG direct-upload size cap (~25MB observed May 2026 -- code-3 error
# "file size exceeds the maximum allowed file size for upload").
# Real cap is documented as 25MB but we use 20MB to be safe.
MAX_DIRECT_UPLOAD_BYTES = 20 * 1024 * 1024


def _split_pdf_to_chunks(src: Path, max_bytes: int = MAX_DIRECT_UPLOAD_BYTES) -> list[Path]:
    """Split a large PDF into N smaller PDFs that each fit under max_bytes.

    Returns list of split file paths. Caller must clean them up. Uses pypdf
    (free, pure-python). Pages are not re-encoded, so size estimate is rough --
    we pack pages until estimated size exceeds 70% of max, then start new part.
    """
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(str(src))
    src_size = src.stat().st_size
    n_pages = len(reader.pages)
    # Average page size in bytes
    avg_page = src_size / max(n_pages, 1)
    # Target pages per part = 70% of max_bytes / avg_page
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
        # If part still too big, re-split it (rare for unusual PDFs)
        if part_path.stat().st_size > max_bytes and (end - start) > 1:
            # Recursively split this single part
            sub = _split_pdf_to_chunks(part_path, max_bytes=max_bytes)
            part_path.unlink(missing_ok=True)
            parts.extend(sub)
        else:
            parts.append(part_path)
        part_idx += 1
    return parts


def upload_pdfs(rag, corpus_name: str, limit: int | None = None) -> list[dict]:
    """Upload Granicus PDFs with LOUDOUN_ prefix to the corpus.

    Oversize PDFs (>20MB) are split into part00, part01, ... using pypdf
    before upload. Each part keeps the LOUDOUN_ prefix on display_name.
    """
    if not PDF_DIR.exists():
        log.warning("PDF dir does not exist: %s", PDF_DIR)
        return []
    index_path = PDF_DIR / "index.json"
    if not index_path.exists():
        log.warning("index.json missing -- did you run granicus_loudoun_scraper?")
        return []
    idx = json.loads(index_path.read_text(encoding="utf-8"))
    downloads = idx.get("downloads", [])
    if limit:
        downloads = downloads[:limit]

    # Existing display_names in corpus -- skip dupes
    existing = set()
    try:
        for f in rag.list_files(corpus_name=corpus_name):
            existing.add(f.display_name)
    except Exception as e:
        log.warning("list_files failed: %s", e)

    uploads: list[dict] = []
    for d in downloads:
        local = PDF_DIR / d["filename"]
        if not local.exists():
            log.warning("Missing file: %s", local)
            continue
        # Display name: LOUDOUN_<date>_<section>_<doc_label>
        # Vertex display_name has a 256-char limit
        section_short = d["section"].replace(" ", "")[:30]
        doc_short = "".join(ch for ch in d["doc_label"] if ch.isalnum() or ch in "_-")[:60]
        display = f"LOUDOUN_{d['date'].replace(' ','').replace(',','')}_{section_short}_clip{d['clip_id']}_{doc_short}"[:240]
        if display in existing:
            log.info("SKIP %s -- already in corpus", display)
            uploads.append({"display_name": display, "status": "exists",
                            "local_path": d["filename"]})
            continue

        # Decide: direct upload (small) vs split-into-parts (large)
        upload_targets: list[tuple[Path, str]] = []  # (path, display_name)
        size = local.stat().st_size
        if size <= MAX_DIRECT_UPLOAD_BYTES:
            upload_targets.append((local, display))
        else:
            log.info("SPLIT  %s (%d KB) -- exceeds %d KB cap",
                     display, size // 1024, MAX_DIRECT_UPLOAD_BYTES // 1024)
            try:
                parts = _split_pdf_to_chunks(local)
            except Exception as e:
                log.warning("FAIL split %s: %s", display, str(e)[:200])
                uploads.append({"display_name": display, "status": "split_failed",
                                "error": str(e)[:200]})
                continue
            for idx, p in enumerate(parts):
                part_display = f"{display}_part{idx:02d}"[:240]
                upload_targets.append((p, part_display))

        for path, dname in upload_targets:
            if dname in existing:
                log.info("SKIP part %s -- already exists", dname)
                uploads.append({"display_name": dname, "status": "exists"})
                continue
            try:
                log.info("UPLOAD %s (%d KB)", dname, path.stat().st_size // 1024)
                res = rag.upload_file(
                    corpus_name=corpus_name,
                    path=str(path),
                    display_name=dname,
                    description=(
                        f"Loudoun County, VA -- {d['section']} -- {d['date']} -- "
                        f"{d['doc_label']} -- src={d['pdf_url']}"
                    ),
                )
                uploads.append({
                    "display_name": dname,
                    "resource_name": getattr(res, "name", None),
                    "status": "uploaded",
                    "size_bytes": path.stat().st_size,
                    "source_clip_id": d["clip_id"],
                    "source_date": d["date"],
                    "source_doc_label": d["doc_label"],
                    "agenda_url": d.get("agenda_url"),
                    "pdf_url": d["pdf_url"],
                    "facility_id": 33,
                    "county": "Loudoun",
                    "is_split_part": path != local,
                })
            except Exception as e:
                log.warning("FAIL upload %s: %s", dname, str(e)[:200])
                uploads.append({"display_name": dname, "status": "failed",
                                "error": str(e)[:200]})
            finally:
                # Clean up split parts after upload (don't delete the source)
                if path != local and path.exists():
                    try:
                        path.unlink()
                    except OSError:
                        pass
    return uploads


def upload_transcripts(rag, corpus_name: str) -> list[dict]:
    """Upload Loudoun transcripts (Belmont, PEC) as text files."""
    existing = set()
    try:
        for f in rag.list_files(corpus_name=corpus_name):
            existing.add(f.display_name)
    except Exception:
        pass

    uploads: list[dict] = []
    for meeting_id, expected_fid, descriptor in LOUDOUN_TRANSCRIPT_MEETINGS:
        with get_conn() as conn:
            m = conn.execute(
                """SELECT m.id, m.title, m.youtube_url, m.facility_id,
                          m.meeting_date, m.transcript_text, f.county, f.name AS facility
                   FROM meetings m JOIN facilities f ON f.id=m.facility_id
                   WHERE m.id=?""",
                (meeting_id,),
            ).fetchone()
        if not m or not m["transcript_text"]:
            log.warning("Skipping m%d -- missing transcript", meeting_id)
            continue
        # Build display name
        safe_title = "".join(ch for ch in m["title"] if ch.isalnum() or ch in "_-")[:80]
        display = f"LOUDOUN_TRANSCRIPT_m{meeting_id}_{safe_title}"[:240]
        if display in existing:
            log.info("SKIP %s -- already in corpus", display)
            uploads.append({"display_name": display, "status": "exists",
                            "meeting_id": meeting_id})
            continue

        # Write transcript to a temp .txt file
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as tf:
            header = (
                f"=== Loudoun County, VA -- Data Center Community Meeting ===\n"
                f"Title: {m['title']}\n"
                f"Meeting Date: {m['meeting_date']}\n"
                f"Facility: {m['facility']} (id={m['facility_id']})\n"
                f"County: {m['county']}\n"
                f"YouTube source: {m['youtube_url']}\n"
                f"Descriptor: {descriptor}\n"
                f"===================================================\n\n"
            )
            tf.write(header + m["transcript_text"])
            tmp_path = tf.name

        try:
            log.info("UPLOAD %s (%d chars)", display, len(m["transcript_text"]))
            res = rag.upload_file(
                corpus_name=corpus_name,
                path=tmp_path,
                display_name=display,
                description=(
                    f"Loudoun County data-center transcript -- {m['title']} -- "
                    f"facility={m['facility']} (id={m['facility_id']}) -- "
                    f"src={m['youtube_url']}"
                ),
            )
            uploads.append({
                "display_name": display,
                "resource_name": getattr(res, "name", None),
                "status": "uploaded",
                "meeting_id": meeting_id,
                "facility_id": m["facility_id"],
                "county": "Loudoun",
                "title": m["title"],
                "source": "YouTube",
                "youtube_url": m["youtube_url"],
                "size_chars": len(m["transcript_text"]),
            })
        except Exception as e:
            log.warning("FAIL upload %s: %s", display, str(e)[:200])
            uploads.append({"display_name": display, "status": "failed",
                            "error": str(e)[:200], "meeting_id": meeting_id})
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    return uploads


def run(pdf_limit: int | None = None, include_transcripts: bool = True) -> dict:
    load_dotenv()
    rag = _vertex_rag()
    corpus_name = _get_corpus_name()
    log.info("Using corpus: %s", corpus_name)

    pdf_uploads = upload_pdfs(rag, corpus_name, limit=pdf_limit)
    log.info("PDF uploads: %d", len(pdf_uploads))

    transcript_uploads = []
    if include_transcripts:
        transcript_uploads = upload_transcripts(rag, corpus_name)
        log.info("Transcript uploads: %d", len(transcript_uploads))

    result = {
        "corpus_name": corpus_name,
        "pdf_uploads": pdf_uploads,
        "transcript_uploads": transcript_uploads,
        "summary": {
            "pdfs_uploaded": sum(1 for u in pdf_uploads if u["status"] == "uploaded"),
            "pdfs_existing": sum(1 for u in pdf_uploads if u["status"] == "exists"),
            "pdfs_failed": sum(1 for u in pdf_uploads if u["status"] == "failed"),
            "transcripts_uploaded": sum(1 for u in transcript_uploads if u["status"] == "uploaded"),
            "transcripts_existing": sum(1 for u in transcript_uploads if u["status"] == "exists"),
            "transcripts_failed": sum(1 for u in transcript_uploads if u["status"] == "failed"),
        },
    }
    OUT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    log.info("Wrote %s", OUT_PATH)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="Cap PDF uploads at N")
    ap.add_argument("--skip-transcripts", action="store_true")
    args = ap.parse_args()
    s = run(pdf_limit=args.limit, include_transcripts=not args.skip_transcripts)
    print(json.dumps(s["summary"], indent=2))
