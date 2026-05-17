"""One-off PWC concern extractor — Gemini Flash over meetings 52, 53, 58.

Re-attribute these meetings' concerns to facility_id=82 (AWS Manassas Tract
South / PW Digital Gateway). Uses the same extraction logic as
services.pre_cache_concerns but force-runs only the targeted PWC meeting set.
"""
from __future__ import annotations

import argparse
import logging
import os

from dotenv import load_dotenv

from .cache import get_conn
from .pre_cache_concerns import extract_concerns_for_meeting, normalize_category

log = logging.getLogger("pwc_concern_extract")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


PWC_MEETING_IDS = [52, 53, 58]
TARGET_FACILITY_ID = 82


def run(force: bool = True) -> dict:
    load_dotenv()
    stats = {"meetings_processed": 0, "concerns_inserted": 0}

    with get_conn() as conn:
        meetings = conn.execute(
            f"""SELECT m.id, m.title, m.facility_id, m.transcript_text,
                       f.name AS facility_name, o.name AS operator_name
                FROM meetings m
                JOIN facilities f ON f.id = m.facility_id
                JOIN operators o ON o.id = f.operator_id
                WHERE m.id IN ({','.join('?' * len(PWC_MEETING_IDS))})""",
            PWC_MEETING_IDS,
        ).fetchall()

    log.info("Targeting %d PWC meetings", len(meetings))

    for m in meetings:
        # We DO NOT delete existing concerns -- additive extraction. If force,
        # we still re-extract because the LLM may find new quotes second pass.
        log.info("Extracting from: id=%d  [%d chars]  title=%s",
                 m["id"], len(m["transcript_text"] or ""), m["title"][:70])
        try:
            concerns = extract_concerns_for_meeting(
                m["id"],
                "AWS Manassas Tract South / PW Digital Gateway",
                "Amazon Web Services",
                m["transcript_text"],
                max_output_tokens=32768,
            )
        except Exception as e:
            log.warning("  Extraction failed: %s", e)
            continue

        # Dedupe by exact-quote match within facility 82
        with get_conn() as conn:
            existing_quotes = {
                row["quote"]
                for row in conn.execute(
                    "SELECT quote FROM concerns WHERE facility_id = ?",
                    (TARGET_FACILITY_ID,),
                ).fetchall()
            }

            inserted_this_meeting = 0
            for c in concerns:
                quote = (c.get("quote") or "")[:1000]
                if not quote or quote in existing_quotes:
                    continue
                cat = normalize_category(c.get("topic_hint") or c.get("category", "other"))
                conn.execute(
                    """INSERT INTO concerns
                           (facility_id, meeting_id, quote, speaker,
                            timestamp_start, category, sentiment, confidence)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        TARGET_FACILITY_ID, m["id"],
                        quote, c.get("speaker"),
                        c.get("timestamp_start"), cat,
                        c.get("sentiment", -0.5), 0.85,
                    ),
                )
                existing_quotes.add(quote)
                inserted_this_meeting += 1
                stats["concerns_inserted"] += 1
        stats["meetings_processed"] += 1
        log.info("  OK %d new concerns inserted (LLM returned %d)",
                 inserted_this_meeting, len(concerns))

    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", default=True)
    args = ap.parse_args()
    s = run(force=args.force)
    print(f"\n{s}")
