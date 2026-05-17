"""One-time setup: create Gemini API File Search store + upload 15 policy PDFs.

Uses Gemini API File Search (https://ai.google.dev/gemini-api/docs/file-search) —
managed RAG built into the Gemini API. Page-level citations, multimodal,
single-key auth.

Run after enabling paid Tier 1 billing on the Gemini API key:
    python -m services.file_search_setup

Idempotent — checks for existing store named 'hyperscope-policy-corpus' and
skips uploads of files that already share a display name.
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from dotenv import load_dotenv

log = logging.getLogger("file_search_setup")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


STORE_DISPLAY_NAME = "hyperscope-policy-corpus"
SEED_PDFS_DIR = Path(__file__).resolve().parent.parent / "data" / "seed_pdfs"


# (display_name, local_filename, custom_metadata)
SEED_FILES: list[tuple[str, str, list[dict]]] = [
    ("JLARC 2024 — Impact of Data Centers in Virginia",
     "jlarc-2024-data-centers.pdf",
     [{"key": "type", "string_value": "legislative_report"},
      {"key": "scope", "string_value": "Virginia"},
      {"key": "year", "numeric_value": 2024},
      {"key": "authority", "string_value": "high"}]),

    ("Loudoun County Data Center Performance Standards §5.05",
     "loudoun-data-center-standards.pdf",
     [{"key": "type", "string_value": "zoning_ordinance"},
      {"key": "county", "string_value": "Loudoun"},
      {"key": "year", "numeric_value": 2023}]),

    ("Prince William County Data Center Opportunity Zone Overlay (DCOZO)",
     "pwc-dcozo.pdf",
     [{"key": "type", "string_value": "zoning_overlay"},
      {"key": "county", "string_value": "Prince William"},
      {"key": "year", "numeric_value": 2023}]),

    ("Fauquier County Comprehensive Plan",
     "fauquier-comp-plan.pdf",
     [{"key": "type", "string_value": "comp_plan"},
      {"key": "county", "string_value": "Fauquier"}]),

    ("Fairfax County 2024 Data Center Zoning Amendment",
     "fairfax-dc-zoning-2024.pdf",
     [{"key": "type", "string_value": "zoning_amendment"},
      {"key": "county", "string_value": "Fairfax"},
      {"key": "year", "numeric_value": 2024}]),

    ("Spotsylvania County Data Center Zoning Provisions",
     "spotsylvania-dc-zoning.pdf",
     [{"key": "type", "string_value": "zoning_ordinance"},
      {"key": "county", "string_value": "Spotsylvania"}]),

    ("Dominion Energy 2024 Integrated Resource Plan",
     "dominion-2024-irp.pdf",
     [{"key": "type", "string_value": "irp"},
      {"key": "utility", "string_value": "Dominion Energy"},
      {"key": "year", "numeric_value": 2024}]),

    ("EPA ENERGY STAR Data Center Best Practices Guide",
     "epa-energystar-dc.pdf",
     [{"key": "type", "string_value": "federal_guidance"},
      {"key": "agency", "string_value": "EPA"}]),

    ("DOE Office of Electricity — Data Center Load Growth + Grid Integration",
     "doe-dc-load-growth.pdf",
     [{"key": "type", "string_value": "federal_guidance"},
      {"key": "agency", "string_value": "DOE"}]),

    ("Uptime Institute Annual Global Data Center Survey",
     "uptime-global-survey.pdf",
     [{"key": "type", "string_value": "industry_benchmark"},
      {"key": "authority", "string_value": "high"}]),

    ("Virginia SCC Final Order — Case PUR-2024-00059 (Wishing Star Substation)",
     "scc-pur-2024-00059.pdf",
     [{"key": "type", "string_value": "scc_order"},
      {"key": "docket", "string_value": "PUR-2024-00059"},
      {"key": "scope", "string_value": "Loudoun"}]),

    ("Virginia SCC Final Order — Case PUR-2023-00153 (Manassas Substation)",
     "scc-pur-2023-00153.pdf",
     [{"key": "type", "string_value": "scc_order"},
      {"key": "docket", "string_value": "PUR-2023-00153"},
      {"key": "scope", "string_value": "Prince William"}]),

    ("Virginia Code § 15.2-2316.6 (Data Center Site Disclosure 2024)",
     "va-code-15-2-2316-6.pdf",
     [{"key": "type", "string_value": "statute"},
      {"key": "year", "numeric_value": 2024}]),

    ("Caroline County Comprehensive Plan (2024 update)",
     "caroline-comp-plan.pdf",
     [{"key": "type", "string_value": "comp_plan"},
      {"key": "county", "string_value": "Caroline"}]),

    ("Stafford County Zoning Ordinance — Industrial Use Provisions",
     "stafford-industrial-zoning.pdf",
     [{"key": "type", "string_value": "zoning_ordinance"},
      {"key": "county", "string_value": "Stafford"}]),
]


def get_or_create_store(client) -> object:
    """Find an existing store w/ our display name, else create one."""
    for store in client.file_search_stores.list():
        if getattr(store, "display_name", None) == STORE_DISPLAY_NAME:
            log.info("Reusing existing File Search store: %s", store.name)
            return store
    log.info("Creating new File Search store: %s", STORE_DISPLAY_NAME)
    return client.file_search_stores.create(config={
        "display_name": STORE_DISPLAY_NAME,
        "embedding_model": "models/gemini-embedding-2",
    })


def upload_seed_pdfs(client, store) -> dict[str, int]:
    """Upload + index any PDFs in SEED_PDFS_DIR that match SEED_FILES list."""
    SEED_PDFS_DIR.mkdir(parents=True, exist_ok=True)
    counts = {"uploaded": 0, "skipped_missing": 0, "skipped_existing": 0, "failed": 0}

    # Map of already-indexed file display names in the store
    try:
        indexed = set()
        for doc in client.file_search_stores.documents.list(file_search_store=store.name):
            disp = getattr(doc, "display_name", None) or getattr(doc, "name", "")
            indexed.add(disp)
        log.info("Store has %d already-indexed documents", len(indexed))
    except Exception:
        indexed = set()

    for display_name, filename, metadata in SEED_FILES:
        local_path = SEED_PDFS_DIR / filename
        if not local_path.exists():
            log.warning("MISSING %s -- skipping (drop the PDF at %s)", filename, local_path)
            counts["skipped_missing"] += 1
            continue
        if display_name in indexed:
            log.info("EXISTS  %s -- already indexed", display_name)
            counts["skipped_existing"] += 1
            continue

        try:
            log.info("UPLOAD  %s", display_name)
            sample = client.files.upload(file=str(local_path), config={"name": display_name})
            op = client.file_search_stores.import_file(
                file_search_store_name=store.name,
                file_name=sample.name,
                custom_metadata=metadata,
            )
            while not op.done:
                time.sleep(3)
                op = client.operations.get(op)
            log.info("OK      %s", display_name)
            counts["uploaded"] += 1
        except Exception as e:
            log.warning("FAIL %s: %s", display_name, str(e)[:200])
            counts["failed"] += 1

    return counts


def main():
    load_dotenv()
    from google import genai
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    log.info("Starting File Search corpus setup. Local PDF dir: %s", SEED_PDFS_DIR)
    store = get_or_create_store(client)
    log.info("Store: %s", store.name)
    stats = upload_seed_pdfs(client, store)
    log.info("Done. %s", stats)
    log.info("=== Store resource name (add to .env as GEMINI_FILE_SEARCH_STORE) ===")
    log.info("    %s", store.name)
    return store


if __name__ == "__main__":
    main()
