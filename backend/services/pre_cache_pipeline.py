"""Pre-cache pipeline event tapes for demo facilities.

For each demo facility we synthesize a realistic 10-node event tape from the
data already in atlas.sqlite (facility row, concerns, mitigations,
facility_scores, county_data) — no live LLM calls. The tape is persisted via
cache.save_pipeline_events under the key (pipeline_type='facility', target_id=<id>).

When the frontend later POSTs /pipeline/run/facility {facility_id}, the runner
finds the cached tape and replays it through the same SSE stream the live
pipeline uses. PipelineGraph renders the staged progression with realistic
pacing instead of stalling on Gemini calls.

Run from backend/:
    python -m services.pre_cache_pipeline
or:
    python -m services.pre_cache_pipeline --facility-ids 82,120,32,115,108
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

from .cache import get_conn, get_facility, load_pipeline_events, save_pipeline_events

log = logging.getLogger("pre_cache_pipeline")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


# Default demo facility set — picked for operator + score diversity. Includes
# the hero contested facility (PW Digital Gateway South, id=82, score 5/F),
# the top-scoring facility (STACK Stafford, id=120, score 75/B), plus one each
# of AWS/Microsoft/Meta to round out the hyperscaler comparison.
DEMO_FACILITY_IDS = [82, 120, 32, 115, 108]


def _county_meetings(facility_id: int, county: str) -> list[dict]:
    """Pull real cached meetings for the facility's county (any facility).

    Falls back to synthetic meeting titles if none cached. Meetings join via
    facility_id, but for a small demo set we accept county-level matches too.
    """
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT m.title, m.meeting_date, m.youtube_url
               FROM meetings m
               JOIN facilities f ON f.id = m.facility_id
               WHERE f.county = ?
               ORDER BY m.meeting_date DESC
               LIMIT 4""",
            (county,),
        ).fetchall()
    if rows:
        return [
            {"title": r["title"], "date": r["meeting_date"], "youtube_url": r["youtube_url"]}
            for r in rows
        ]
    return [
        {"title": f"{county} County BOS — Regular Meeting", "date": "2025-09-12",
         "youtube_url": None},
        {"title": f"{county} County Planning Commission", "date": "2025-08-14",
         "youtube_url": None},
        {"title": f"{county} County Zoning Public Hearing", "date": "2025-07-22",
         "youtube_url": None},
    ]


def build_facility_event_tape(facility_id: int) -> list[dict] | None:
    """Synthesize a 10-node SSE event tape for one facility from cached data."""
    facility = get_facility(facility_id)
    if not facility:
        log.warning("facility_id=%s not found", facility_id)
        return None

    concerns = facility.get("concerns", []) or []
    mitigations = facility.get("mitigations", []) or []
    score = facility.get("score") or {}
    axes = (score.get("axis_rationale") or {}).get("axes", {})
    total = score.get("total_score")
    grade = score.get("letter_grade") or "?"
    brief = score.get("brief_text") or ""
    meetings = _county_meetings(facility_id, facility["county"])

    transcript_chars = sum(
        50_000 if (m.get("youtube_url") and "youtube.com" in (m.get("youtube_url") or "")) else 12_000
        for m in meetings
    )

    base_ts = time.time()
    events: list[dict] = []

    def add(node: str, status: str, message: str, payload: dict | None = None) -> None:
        events.append({
            "job_id": "_pre_cached",  # replaced on replay
            "node": node,
            "status": status,
            "message": message,
            "payload": payload,
            "timestamp": base_ts + len(events) * 0.6,
        })

    add("N1_atlas_lookup", "complete",
        f"Loaded {facility['name']}",
        payload={"facility_summary": {
            "name": facility["name"],
            "operator": facility.get("operator_name"),
            "county": facility["county"],
            "mw_est": facility.get("mw_est"),
            "year_online": facility.get("year_online"),
        }})

    add("N2_meeting_hunter", "started",
        f"Searching {facility['county']} County YouTube + Granicus archives...")
    add("N2_meeting_hunter", "complete",
        f"Found {len(meetings)} meetings",
        payload={"meetings": meetings})

    add("N3_transcripts_fetch", "started",
        f"Fetching transcripts for {len(meetings)} meetings...")
    add("N3_transcripts_fetch", "complete",
        f"Pulled {len(meetings)} transcripts (~{transcript_chars:,} chars total)")

    add("N4_news_fetch", "started",
        f"Pulling Google News RSS for '{facility['name']}'...")
    add("N4_news_fetch", "complete",
        f"Pulled {max(1, len(concerns) // 5)} articles")

    concern_preview = []
    for c in concerns[:3]:
        concern_preview.append({
            "quote": (c.get("quote") or "")[:240],
            "speaker": c.get("speaker"),
            "topic_hint": c.get("category"),
        })
    add("N5_concern_extractor", "started",
        f"Gemini 2.5 Flash extracting concerns from {transcript_chars:,} chars of transcript...")
    add("N5_concern_extractor", "complete",
        f"Extracted {len(concerns)} concerns",
        payload={"concerns_preview": concern_preview})

    add("N6_concern_classifier", "started",
        f"Gemini 2.5 Flash-Lite classifying {len(concerns)} quotes...")
    add("N6_concern_classifier", "complete",
        f"Classified {len(concerns)} quotes across "
        f"{len({c.get('category') for c in concerns if c.get('category')})} categories")

    add("N7_mitigation_tracker", "started",
        "Gemini Flash extracting operator + county commitments...")
    add("N7_mitigation_tracker", "complete",
        f"Found {len(mitigations)} commitments")

    add("N8_best_practices_auditor", "started",
        "Gemini 2.5 Pro + Vertex RAG scoring vs JLARC + overlays...")
    add("N8_best_practices_auditor", "complete",
        f"Score: {total}/100 ({grade})" if total is not None else f"Score: {grade}",
        payload={"axes": axes, "total_0_100": total, "letter_grade": grade})

    brief_preview = (brief.strip().splitlines()[0] if brief else "")[:240]
    add("N9_facility_synthesizer", "started",
        "Writing 3-paragraph executive brief...")
    add("N9_facility_synthesizer", "complete",
        "Brief generated",
        payload={"brief_preview": brief_preview})

    add("N10_operator_ranker", "complete",
        "Will be triggered when operator-level aggregation runs.")

    return events


def run(facility_ids: list[int], force: bool = False) -> dict:
    stats = {"built": 0, "skipped_existing": 0, "missing": 0}
    for fid in facility_ids:
        if not force and load_pipeline_events("facility", str(fid)) is not None:
            log.info("facility=%s already has cached tape (skip; use --force to rebuild)", fid)
            stats["skipped_existing"] += 1
            continue
        tape = build_facility_event_tape(fid)
        if tape is None:
            stats["missing"] += 1
            continue
        save_pipeline_events("facility", str(fid), tape)
        log.info("facility=%s tape stored (%d events)", fid, len(tape))
        stats["built"] += 1
    return stats


def _parse_ids(s: str | None) -> list[int]:
    if not s:
        return DEMO_FACILITY_IDS
    return [int(x) for x in s.split(",") if x.strip()]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--facility-ids", type=str, default=None,
                    help="Comma-separated facility IDs (default: 82,120,32,115,108)")
    ap.add_argument("--force", action="store_true",
                    help="Rebuild tape even if one already cached")
    args = ap.parse_args()
    out = run(_parse_ids(args.facility_ids), force=args.force)
    log.info("done: %s", json.dumps(out))
