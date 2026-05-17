"""Run Gemini Flash concern_extractor on every cached transcript.

For each meeting with transcript_available=1, extract community concerns
via Gemini 2.5 Flash (1M context, full transcript in one call) and write
them to the concerns table w/ verified speaker + timestamp_start.

This replaces the curated seed_real_concerns demo set with real LLM-extracted
quotes. Both can coexist (seed_real_concerns is human-verified ground truth).

Run after: atlas_seed + seed_transcripts. Idempotent — checks for existing
concerns and re-runs only if --force.
"""
from __future__ import annotations

import argparse
import json
import logging
import os

from dotenv import load_dotenv
from .cache import get_conn

log = logging.getLogger("pre_cache_concerns")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


VALID_CATEGORIES = {"water", "noise", "traffic", "power", "tax",
                    "viewshed", "land-use", "transparency", "health", "other"}


def normalize_category(raw: str) -> str:
    if not raw:
        return "other"
    r = raw.lower().strip()
    if r in VALID_CATEGORIES:
        return r
    # Common aliases
    aliases = {
        "land use": "land-use", "land_use": "land-use",
        "zoning": "land-use", "setback": "land-use", "setbacks": "land-use",
        "noise pollution": "noise",
        "traffic safety": "traffic",
        "power grid": "power", "energy": "power", "grid": "power",
        "tax revenue": "tax", "taxes": "tax", "financial": "tax",
        "water quality": "water", "water usage": "water",
        "view": "viewshed", "aesthetic": "viewshed", "screening": "viewshed",
        "process": "transparency", "disclosure": "transparency",
    }
    for k, v in aliases.items():
        if k in r:
            return v
    return "other"


def extract_concerns_for_meeting(meeting_id: int, facility_name: str, operator: str,
                                 transcript: str, max_output_tokens: int = 32768) -> list[dict]:
    """Extract concerns from a transcript via Gemini Flash 1M context.

    For very large transcripts (>40k chars), uses higher max_output_tokens
    so the model has room to enumerate the full concern list.
    """
    from pipelines.llm_clients import gemini_complete
    from pipelines.prompts import SYS_CONCERN_EXTRACTOR

    prompt = (
        f"Facility: {facility_name}\n"
        f"Operator: {operator}\n"
        f"Meeting transcripts follow. Extract concerns per the system instructions.\n"
        f"IMPORTANT: Return STRICT JSON array only. No prose preamble. No trailing comments. "
        f"Properly escape quotes inside string values. If a quote contains a single quote, keep it. "
        f"Cap the list at 25 most-substantive concerns even if the transcript has more.\n\n"
        f"---\n{transcript}\n---"
    )

    out = gemini_complete(
        os.getenv("GEMINI_FLASH_MODEL", "gemini-2.5-flash"),
        prompt,
        system=SYS_CONCERN_EXTRACTOR,
        response_json=True,
        max_tokens=max_output_tokens,
    )
    if not out:
        log.warning("Empty response for meeting %d", meeting_id)
        return []
    # Strip markdown fences if Gemini wrapped JSON in ```json ... ```
    s = out.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s
        if s.endswith("```"):
            s = s.rsplit("```", 1)[0]
    try:
        parsed = json.loads(s)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict) and "concerns" in parsed:
            return parsed["concerns"]
        log.warning("Non-list response for meeting %d: %s", meeting_id, str(parsed)[:200])
        return []
    except json.JSONDecodeError as e:
        # Best-effort: find the largest valid JSON array prefix
        log.warning("JSON decode failed for meeting %d: %s (response len=%d)", meeting_id, e, len(s))
        # Try truncating at last complete object boundary
        last_brace = s.rfind("}")
        if last_brace > 0:
            candidate = s[:last_brace + 1] + "]"
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, list):
                    log.info("  Recovered %d concerns from truncated JSON", len(parsed))
                    return parsed
            except json.JSONDecodeError:
                pass
        return []


def run(force: bool = False) -> dict:
    load_dotenv()
    stats = {"meetings_processed": 0, "concerns_inserted": 0, "meetings_skipped": 0}

    with get_conn() as conn:
        meetings = conn.execute(
            """SELECT m.id, m.title, m.facility_id, m.transcript_text,
                      f.name AS facility_name, o.name AS operator_name
               FROM meetings m
               JOIN facilities f ON f.id = m.facility_id
               JOIN operators o ON o.id = f.operator_id
               WHERE m.transcript_available = 1 AND m.transcript_text IS NOT NULL
               ORDER BY length(m.transcript_text) DESC"""
        ).fetchall()
        log.info("Found %d meetings w/ transcripts", len(meetings))

    for m in meetings:
        with get_conn() as conn:
            existing = conn.execute(
                "SELECT COUNT(*) AS n FROM concerns WHERE meeting_id = ?",
                (m["id"],),
            ).fetchone()["n"]
        if existing > 0 and not force:
            log.info("  SKIP %s -- already has %d concerns", m["title"][:60], existing)
            stats["meetings_skipped"] += 1
            continue

        log.info("Extracting from: %s [%d chars]", m["title"][:70], len(m["transcript_text"]))
        try:
            concerns = extract_concerns_for_meeting(
                m["id"], m["facility_name"], m["operator_name"], m["transcript_text"],
            )
        except Exception as e:
            log.warning("  Extraction failed: %s", e)
            continue

        with get_conn() as conn:
            for c in concerns:
                cat = normalize_category(c.get("topic_hint") or c.get("category", "other"))
                conn.execute(
                    """INSERT INTO concerns
                           (facility_id, meeting_id, quote, speaker,
                            timestamp_start, category, sentiment, confidence)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        m["facility_id"], m["id"],
                        c.get("quote", "")[:1000], c.get("speaker"),
                        c.get("timestamp_start"), cat,
                        c.get("sentiment", -0.5), 0.85,
                    ),
                )
                stats["concerns_inserted"] += 1
        stats["meetings_processed"] += 1
        log.info("  OK %d concerns extracted", len(concerns))

    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true",
                    help="Re-extract even if meeting already has concerns")
    args = ap.parse_args()
    s = run(force=args.force)
    print(f"\n{s}")
