"""Reclassify catch-all transcripts to specific facilities + re-extract concerns.

Background
----------
The atlas seeding pipeline created a catch-all facility ("TAC: Northern Virginia",
id=618 as of 2026-05-17) to hold YouTube-discovered transcripts whose specific
facility wasn't known. ~25 transcripts ended up there spanning MULTIPLE counties
(Loudoun, Spotsylvania, Frederick, Goochland, Charles County MD, Mason WV, etc.)
and non-VA topics (West Virginia, Maryland, Georgia, France).

This module fixes that by:
1. Listing every transcript on the catch-all facility.
2. Classifying each one (county + specific facility) with Gemini 2.5 Flash.
3. Mapping the classification onto an existing facility in the atlas.
4. Re-attributing the meeting + existing concerns (UPDATE rows).
5. Re-extracting concerns against the new facility (idempotent dedupe by
   (facility_id, quote)).
6. Leaving non-VA transcripts on the catch-all with a note in `summary`.

Re-runnable. Idempotent. Reads from .env (GCP_PROJECT_ID, GCP_REGION for Vertex,
falls back to GEMINI_API_KEY for AI Studio).

Usage
-----
    python -m services.transcript_reattribute [--apply] [--catch-all 618]

Without --apply, prints the plan and does not modify the DB.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from services.cache import get_conn

log = logging.getLogger("transcript_reattribute")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


CATCH_ALL_DEFAULT_ID = 618  # TAC: Northern Virginia (the inventory bucket)
# Legacy bucket per original task description (kept in case data shifts back):
LEGACY_BUCKET_IDS = {80, 618}

# Manual overrides for known-ambiguous transcripts. Established via the legacy
# reattribute_loudoun module + title-level verification.
#
# Keys:  meeting_id (int)
# Values: {"action": "leave"|"reattribute", "county"?: str, "state"?: str, "note"?: str}
MANUAL_OVERRIDES: dict[int, dict] = {
    # "Coalition to Protect Frederick County" = Maryland advocacy group.
    # Gemini sometimes returns state=VA; these are all MD.
    59:  {"action": "leave", "state": "MD",
          "note": "Coalition to Protect Frederick County (MD advocacy)"},
    72:  {"action": "leave", "state": "MD",
          "note": "Coalition to Protect Frederick County (MD advocacy)"},
    74:  {"action": "leave", "state": "MD",
          "note": "Coalition to Protect Frederick County (MD advocacy)"},
    101: {"action": "leave", "state": "MD",
          "note": "Coalition to Protect Frederick County (MD advocacy)"},
    # Tony Carter / Happy Creek = Frederick County, VA supervisor race.
    89:  {"action": "reattribute_county", "county": "Frederick", "state": "VA",
          "note": "Tony Carter / Happy Creek = Frederick County, VA"},
    # WTOP Politics Hour — regional DC-area discussion, not single county.
    73:  {"action": "leave", "state": "VA",
          "note": "WTOP Politics Hour — multi-jurisdiction DC-area"},
    # Western VA Water Authority = Roanoke region, not in atlas.
    68:  {"action": "leave", "state": "VA",
          "note": "Western VA Water Authority (Roanoke region)"},
    # Microsoft Google Hacking video = French security researcher, region-mixed.
    91:  {"action": "leave", "state": "OTHER",
          "note": "Microsoft Google Hacking video (FR, region-mixed)"},
}


CLASSIFIER_SYSTEM = (
    "You classify data-center community meeting transcripts. "
    "Return ONLY strict JSON. No prose. No markdown. "
    "Fields: county (string), state (string, 2-letter code preferred: VA/MD/WV/GA/etc), "
    "facility_match (string), confidence (1-5), sentiment_summary (one short sentence <=120 chars). "
    "For VA use canonical county names (Loudoun, Fairfax, Prince William, Spotsylvania, Stafford, "
    "Frederick, Fauquier, Culpeper, Albemarle, Henrico, Hanover, Mecklenburg, Goochland, Louisa, "
    "Caroline, Fredericksburg/King George, Richmond/Henrico). Multi-VA county -> MULTI_VA. "
    "Non-VA -> county=OTHER + state=actual code. Too generic -> county=UNKNOWN. "
    "facility_match: specific facility name if discussed; else GENERAL."
)


def _gemini_classify_call(prompt: str) -> str:
    """Direct Vertex call with thinking disabled — needed because Flash 2.5
    burns its output budget on thinking tokens by default, leaving truncated JSON.
    """
    from google import genai
    from google.genai import types

    if os.getenv("GCP_PROJECT_ID"):
        client = genai.Client(
            vertexai=True,
            project=os.getenv("GCP_PROJECT_ID"),
            location=os.getenv("GCP_REGION", "us-central1"),
        )
    else:
        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

    cfg = types.GenerateContentConfig(
        system_instruction=CLASSIFIER_SYSTEM,
        max_output_tokens=512,
        response_mime_type="application/json",
        thinking_config=types.ThinkingConfig(thinking_budget=0),
    )
    resp = client.models.generate_content(
        model=os.getenv("GEMINI_FLASH_MODEL", "gemini-2.5-flash"),
        contents=prompt,
        config=cfg,
    )
    return resp.text or ""


def classify_transcript(title: str, preview: str) -> dict:
    """Classify a single transcript via Gemini Flash. Returns the parsed JSON dict
    (with safe defaults if parsing fails).
    """
    prompt = (
        f"Title: {title}\n\n"
        f"Transcript preview (first 6000 chars):\n---\n{preview[:6000]}\n---\n\n"
        f"Identify the primary county/state and any specific facility named. Return strict JSON."
    )
    try:
        raw = _gemini_classify_call(prompt)
    except Exception as e:
        log.warning("Gemini classify call failed: %s", e)
        raw = ""
    s = (raw or "").strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s
        if s.endswith("```"):
            s = s.rsplit("```", 1)[0]
    try:
        parsed = json.loads(s)
        return {
            "county": parsed.get("county", "UNKNOWN") or "UNKNOWN",
            "state": parsed.get("state", "VA") or "VA",
            "facility_match": parsed.get("facility_match", "GENERAL") or "GENERAL",
            "confidence": int(parsed.get("confidence", 1) or 1),
            "sentiment_summary": parsed.get("sentiment_summary", "")[:300],
        }
    except Exception as e:
        log.warning("Classifier JSON parse failed (%s) raw=%r", e, raw[:200])
        return {"county": "UNKNOWN", "state": "VA", "facility_match": "GENERAL",
                "confidence": 1, "sentiment_summary": ""}


def build_county_target_map(conn) -> dict[str, int]:
    """For each VA county, pick the highest-MW analyzed (mw_est non-null) facility
    as the representative bucket for transcripts mapped to that county.
    """
    rows = conn.execute(
        """SELECT id, name, county, mw_est FROM facilities
           WHERE state='VA' AND mw_est IS NOT NULL
           ORDER BY county, mw_est DESC"""
    ).fetchall()
    chosen: dict[str, int] = {}
    for r in rows:
        if r["county"] and r["county"] not in chosen:
            chosen[r["county"]] = r["id"]
    return chosen


def build_facility_name_index(conn) -> list[tuple[int, str, str]]:
    """List of (id, name_lower, county) for facility-name fuzzy matching."""
    rows = conn.execute(
        "SELECT id, name, county FROM facilities WHERE state='VA' AND name IS NOT NULL"
    ).fetchall()
    return [(r["id"], (r["name"] or "").lower(), r["county"] or "") for r in rows]


def match_specific_facility(facility_match: str, facility_index) -> int | None:
    """If facility_match names a specific data-center facility, find its id in the
    atlas via case-insensitive substring match. Returns id or None.
    """
    if not facility_match or facility_match.upper() == "GENERAL":
        return None
    needle = facility_match.lower().strip()
    if len(needle) < 4:
        return None
    # Reject generic strings the classifier might emit
    if needle in {"data center", "data centers", "datacenter", "various",
                  "n/a", "none", "multiple"}:
        return None
    # Score candidates by length of match (longer name match = stronger).
    best = None
    best_score = 0
    for fid, name, _ in facility_index:
        if needle in name:
            score = len(needle)
            if score > best_score:
                best_score = score
                best = fid
        elif name and name in needle and len(name) >= 8:
            # Atlas name fully contained in classifier output
            score = len(name)
            if score > best_score:
                best_score = score
                best = fid
    return best


def re_extract_concerns_for_meeting(meeting_id: int, facility_id: int, conn) -> int:
    """Re-run pre_cache_concerns.extract_concerns_for_meeting against the new
    facility binding. Dedupes by (facility_id, quote) — only inserts new rows.
    Returns count of new concerns inserted.
    """
    from services.pre_cache_concerns import (
        extract_concerns_for_meeting,
        normalize_category,
    )

    m = conn.execute(
        """SELECT m.id, m.title, m.transcript_text,
                  f.name AS facility_name, o.name AS operator_name
           FROM meetings m
           JOIN facilities f ON f.id = m.facility_id
           JOIN operators o ON o.id = f.operator_id
           WHERE m.id = ?""",
        (meeting_id,),
    ).fetchone()
    if not m or not m["transcript_text"]:
        return 0

    try:
        concerns = extract_concerns_for_meeting(
            m["id"], m["facility_name"], m["operator_name"], m["transcript_text"]
        )
    except Exception as e:
        log.warning("Extraction failed for meeting %d: %s", meeting_id, e)
        return 0

    # Pre-load existing quotes for this facility for dedup
    existing = {
        row["quote"]
        for row in conn.execute(
            "SELECT quote FROM concerns WHERE facility_id = ?", (facility_id,)
        ).fetchall()
    }

    inserted = 0
    for c in concerns:
        quote = (c.get("quote") or "")[:1000]
        if not quote or quote in existing:
            continue
        cat = normalize_category(c.get("topic_hint") or c.get("category", "other"))
        conn.execute(
            """INSERT INTO concerns
                   (facility_id, meeting_id, quote, speaker,
                    timestamp_start, category, sentiment, confidence)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                facility_id, meeting_id, quote, c.get("speaker"),
                c.get("timestamp_start"), cat,
                c.get("sentiment", -0.5), 0.85,
            ),
        )
        existing.add(quote)
        inserted += 1
    return inserted


def run(catch_all_id: int = CATCH_ALL_DEFAULT_ID, apply: bool = False,
        max_meetings: int = 200, skip_extraction: bool = False) -> dict:
    load_dotenv()

    with get_conn() as conn:
        county_target = build_county_target_map(conn)
        facility_index = build_facility_name_index(conn)
        log.info("County → representative facility map (%d counties):", len(county_target))
        for cnty, fid in sorted(county_target.items()):
            log.info("    %-30s -> %d", cnty, fid)

        meetings = conn.execute(
            """SELECT m.id, m.title, m.facility_id,
                      SUBSTR(m.transcript_text, 1, 6000) AS preview,
                      LENGTH(m.transcript_text) AS chars
               FROM meetings m
               WHERE m.facility_id = ?
                 AND m.transcript_available = 1
                 AND m.transcript_text IS NOT NULL
               ORDER BY chars DESC
               LIMIT ?""",
            (catch_all_id, max_meetings),
        ).fetchall()
    log.info("Found %d transcripts on catch-all facility_id=%d", len(meetings), catch_all_id)

    plan: list[dict] = []
    counts_by_target: Counter = Counter()
    counts_action: Counter = Counter()

    for m in meetings:
        log.info("Classifying meeting %d (%d chars): %s", m["id"], m["chars"], m["title"][:80])
        c = classify_transcript(m["title"], m["preview"] or "")
        county = c["county"]
        state = (c.get("state") or "VA").upper()
        facility_match = c["facility_match"]
        confidence = c["confidence"]
        summary = c["sentiment_summary"]
        log.info("    -> county=%s state=%s facility=%s conf=%d",
                 county, state, facility_match, confidence)

        override = MANUAL_OVERRIDES.get(m["id"])
        override_note = None
        if override:
            override_note = override.get("note")
            if override.get("county"):
                county = override["county"]
            if override.get("state"):
                state = override["state"].upper()
            log.info("    OVERRIDE applied: %s", override_note)

        # First: try specific facility match by name (skip if override forces leave).
        if override and override["action"] == "leave":
            target_fid = None
        else:
            target_fid = match_specific_facility(facility_match, facility_index)

        # Second: county-level fallback.
        if target_fid is None and county in county_target:
            target_fid = county_target[county]

        # Decide action.
        if override and override["action"] == "leave":
            action = "leave_catch_all"
            target_fid = catch_all_id
        elif county in ("OTHER", "UNKNOWN", "MULTI_VA") or state not in ("VA", "VIRGINIA"):
            action = "leave_catch_all"
            target_fid = catch_all_id
        elif target_fid is None:
            action = "leave_no_target"
            target_fid = catch_all_id
        elif target_fid == catch_all_id:
            action = "leave_same"
        else:
            action = "reattribute"
            counts_by_target[target_fid] += 1

        counts_action[action] += 1

        plan.append({
            "meeting_id": m["id"],
            "title": m["title"][:120],
            "old_facility_id": m["facility_id"],
            "new_facility_id": target_fid,
            "predicted_county": county,
            "predicted_state": state,
            "facility_match": facility_match,
            "classifier_confidence": confidence,
            "sentiment_summary": summary,
            "manual_override": override_note,
            "action": action,
        })

    log.info("Action distribution: %s", dict(counts_action))
    log.info("Target facility distribution: %s", dict(counts_by_target))

    # Persist plan to cache for re-runs.
    cache_dir = Path(__file__).resolve().parent.parent / "data" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    log_path = cache_dir / "transcript_reattribute_log.json"
    log_path.write_text(
        json.dumps(
            {"catch_all_id": catch_all_id, "plan": plan,
             "action_summary": dict(counts_action),
             "target_distribution": dict(counts_by_target)},
            indent=2,
        ),
        encoding="utf-8",
    )
    log.info("Wrote plan to %s", log_path)

    result = {
        "plan": plan,
        "action_summary": dict(counts_action),
        "target_distribution": dict(counts_by_target),
    }

    if not apply:
        log.info("DRY RUN — pass --apply to update DB")
        return result

    # ------ APPLY ------
    updated_meetings = 0
    moved_concerns = 0
    new_concerns_total = 0
    new_concerns_per_meeting: list[dict] = []
    notes_set = 0

    with get_conn() as conn:
        for p in plan:
            mid = p["meeting_id"]
            new_fid = p["new_facility_id"]
            action = p["action"]

            if action == "reattribute":
                conn.execute("UPDATE meetings SET facility_id=? WHERE id=?", (new_fid, mid))
                updated_meetings += 1
                cur = conn.execute(
                    "UPDATE concerns SET facility_id=? WHERE meeting_id=?",
                    (new_fid, mid),
                )
                moved_concerns += cur.rowcount or 0

            # For every classifier output, persist its sentiment summary in
            # meetings.summary so the UI surfaces context even when the row stays
            # on the catch-all bucket.
            if p.get("sentiment_summary"):
                note = (f"[Auto-classified {p['predicted_county']}, "
                        f"{p['predicted_state']}] {p['sentiment_summary']}")
                conn.execute(
                    "UPDATE meetings SET summary=? WHERE id=?",
                    (note[:500], mid),
                )
                notes_set += 1

            # Re-extract concerns against the new facility binding (or current).
            if not skip_extraction and action in ("reattribute", "leave_same"):
                n_new = re_extract_concerns_for_meeting(mid, new_fid, conn)
                new_concerns_total += n_new
                new_concerns_per_meeting.append(
                    {"meeting_id": mid, "facility_id": new_fid,
                     "title": p["title"][:80], "n_concerns_added": n_new,
                     "action": action})

    log.info("APPLIED: %d meetings moved, %d existing concerns re-pointed, "
             "%d new concerns extracted, %d summary notes set",
             updated_meetings, moved_concerns, new_concerns_total, notes_set)

    result["applied"] = {
        "meetings_updated": updated_meetings,
        "existing_concerns_repointed": moved_concerns,
        "new_concerns_extracted": new_concerns_total,
        "summary_notes_set": notes_set,
        "per_meeting": new_concerns_per_meeting,
    }
    # Persist post-apply state
    log_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="Actually update the DB. Without this, dry-run only.")
    ap.add_argument("--catch-all", type=int, default=CATCH_ALL_DEFAULT_ID,
                    help="Facility id used as catch-all bucket (default 618)")
    ap.add_argument("--max-meetings", type=int, default=200)
    ap.add_argument("--skip-extraction", action="store_true",
                    help="Skip the concern re-extraction step (only move rows).")
    args = ap.parse_args()
    r = run(
        catch_all_id=args.catch_all, apply=args.apply,
        max_meetings=args.max_meetings, skip_extraction=args.skip_extraction,
    )
    print(json.dumps({"action_summary": r["action_summary"],
                      "target_distribution": r["target_distribution"],
                      "applied": r.get("applied", {}).get("meetings_updated") if r.get("applied") else None,
                      "new_concerns": r.get("applied", {}).get("new_concerns_extracted")},
                     indent=2))
