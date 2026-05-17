"""One-time Vertex AI RAG Engine setup.

Creates corpus 'hyperscope-policy-corpus' (RAG Managed DB backend, no GCS
required) + imports PDFs from data/seed_pdfs/ w/ page-level chunking.

Run after `gcloud auth application-default login`:
    python -m services.vertex_rag_setup
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

log = logging.getLogger("vertex_rag_setup")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

CORPUS_DISPLAY_NAME = "hyperscope-policy-corpus"
SEED_PDFS_DIR = Path(__file__).resolve().parent.parent / "data" / "seed_pdfs"


def get_or_create_corpus():
    from vertexai import rag
    project = os.getenv("GCP_PROJECT_ID")
    region = os.getenv("GCP_REGION", "us-central1")
    if not project:
        raise RuntimeError("GCP_PROJECT_ID env var missing.")
    import vertexai
    vertexai.init(project=project, location=region)

    # New projects in us-central1 must explicitly opt in to serverless RAG mode
    # (Spanner mode is allowlisted-only). Set the engine config once.
    try:
        log.info("Configuring RAG Engine for serverless mode...")
        rag_engine_config = rag.RagEngineConfig(
            rag_managed_db_config=rag.RagManagedDbConfig(basic=rag.Basic()),
        )
        rag.update_rag_engine_config(rag_engine_config=rag_engine_config)
        log.info("Serverless mode configured.")
    except Exception as e:
        # If already in serverless mode, update_rag_engine_config may noop or error;
        # tolerate + continue
        log.info("update_rag_engine_config: %s (proceeding)", str(e)[:120])

    for c in rag.list_corpora():
        if c.display_name == CORPUS_DISPLAY_NAME:
            log.info("Reusing existing corpus: %s", c.name)
            return c
    log.info("Creating corpus: %s", CORPUS_DISPLAY_NAME)
    corpus = rag.create_corpus(
        display_name=CORPUS_DISPLAY_NAME,
        description="Virginia data center policy + regulatory documents for the Best-Practices Auditor agent",
    )
    log.info("Created corpus: %s", corpus.name)
    return corpus


def upload_seed_pdfs(corpus) -> dict:
    """Upload PDFs in data/seed_pdfs/ to the corpus.

    Vertex RAG upload_file supports direct file upload (no GCS needed) up to
    ~100MB per file. Chunking happens automatically server-side.
    """
    from vertexai import rag
    SEED_PDFS_DIR.mkdir(parents=True, exist_ok=True)
    counts = {"uploaded": 0, "skipped_existing": 0, "failed": 0}

    existing_files = set()
    try:
        for f in rag.list_files(corpus_name=corpus.name):
            existing_files.add(f.display_name)
    except Exception:
        pass

    pdfs = sorted(SEED_PDFS_DIR.glob("*.pdf"))
    if not pdfs:
        log.warning("No PDFs in %s", SEED_PDFS_DIR)
        return counts

    for pdf in pdfs:
        display = pdf.stem
        if display in existing_files:
            log.info("EXISTS  %s -- already in corpus", display)
            counts["skipped_existing"] += 1
            continue
        try:
            log.info("UPLOAD  %s (%d KB)", display, pdf.stat().st_size // 1024)
            rag.upload_file(
                corpus_name=corpus.name,
                path=str(pdf),
                display_name=display,
                description=f"Virginia data center policy doc: {display}",
            )
            log.info("OK      %s", display)
            counts["uploaded"] += 1
        except Exception as e:
            log.warning("FAIL %s: %s", display, str(e)[:200])
            counts["failed"] += 1

    return counts


def main():
    load_dotenv()
    log.info("Project=%s  Region=%s",
             os.getenv("GCP_PROJECT_ID"), os.getenv("GCP_REGION", "us-central1"))
    corpus = get_or_create_corpus()
    log.info("Corpus resource name: %s", corpus.name)
    log.info("Local PDF dir: %s", SEED_PDFS_DIR)
    stats = upload_seed_pdfs(corpus)
    log.info("Done. %s", stats)
    log.info("=== Add to .env ===")
    log.info("VERTEX_RAG_CORPUS=%s", corpus.name)
    return corpus


if __name__ == "__main__":
    main()
