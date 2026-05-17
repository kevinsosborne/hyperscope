"""Re-attribute mis-bucketed meetings to the correct VA facility.

Background:
- facility_id=80 (Yondr Ashburn planned) was used as a catch-all bucket for
  YouTube-discovered transcripts, including many that aren't Loudoun (PWC,
  Goochland, Charles County, Stafford, Fairfax, Frederick, WV, etc.).
- Spot-check confirmed: transcripts titled "Data Centers Zoning Ordinance
  Amendment Community Meeting" (ids 55, 63, 66, 75) are FAIRFAX County
  hearings (Carmen Bishop is the Fairfax zoning admin), not Loudoun. The
  task description guessed Loudoun, but the primary source disagrees.

Approach:
1. For every meeting at facility_id=80 (the bucket), grab title + first
   2000 chars of transcript.
2. Classify via Gemini Flash: which county is this primarily about?
   Use Loudoun mention-count, Fairfax mention-count, etc. as a cheap
   tie-break heuristic before calling the model.
3. If county != current facility county, re-attribute to the highest-MW
   facility in the correct county (as a representative bucket).
4. Persist mapping to data/cache/granicus_loudoun/reattribution_log.json
5. Re-run concern extraction for re-attributed meetings.

Usage:
    python -m services.reattribute_loudoun [--apply]

Run without --apply for a dry-run preview.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from services.cache import get_conn

log = logging.getLogger("reattribute_loudoun")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


# County keyword counters (verbatim mentions in transcript text).
# We weight Loudoun-specific officials/places (Ashburn, Sterling, Dulles,
# Briar Woods) heavily to disambiguate from generic "Northern Virginia."
COUNTY_KEYWORDS: dict[str, list[str]] = {
    "Loudoun": ["Loudoun", "Ashburn", "Sterling", "Dulles", "Leesburg",
                "Belmont", "Briar Woods", "Brambleton", "Lansdowne", "Stone Ridge"],
    "Fairfax": ["Fairfax", "Reston", "Herndon", "Vienna", "Tysons", "Chantilly",
                "Carmen Bishop", "Springfield", "Annandale"],
    "Prince William": ["Prince William", "Manassas", "Gainesville", "Bristow",
                       "Haymarket", "Digital Gateway", "Sudley", "Yeung",
                       "PW Digital", "Cosmos"],
    "Spotsylvania": ["Spotsylvania"],
    "Stafford": ["Stafford", "Mowski"],
    "Frederick": ["Frederick County", "Frederick, VA", "Happy Creek"],
    "Fauquier": ["Fauquier", "Warrenton"],
    "Culpeper": ["Culpeper"],
    "Caroline": ["Caroline County"],
    "Albemarle": ["Albemarle"],
    "Mecklenburg": ["Mecklenburg"],
    "Goochland": ["Goochland"],
    "Louisa": ["Louisa County"],
    "Henrico": ["Henrico"],
    "Charles": ["Charles County"],
    "Hanover": ["Hanover County", "Hunting Hawk"],
    "OUT_OF_VA": ["West Virginia", "Mason County", "Maryland", "MoCo",
                  "Montgomery County", "Valdosta", "Georgia", "Tampa"],
}

# Representative facility per VA county. We bucket re-attributed meetings
# here so the facility detail page shows them.
# Found via: SELECT id,name,county FROM facilities WHERE county=X ORDER BY mw_est DESC LIMIT 1
COUNTY_REPRESENTATIVE_FACILITY: dict[str, int] = {
    # filled at runtime below
}


def _build_county_facility_map() -> dict[str, int]:
    """Pick the largest facility per county as the bucket. Run once."""
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, name, county FROM facilities WHERE state='VA'
               ORDER BY county, COALESCE(mw_est, 0) DESC"""
        ).fetchall()
    chosen: dict[str, int] = {}
    for r in rows:
        c = r["county"]
        if c and c not in chosen:
            chosen[c] = r["id"]
    return chosen


def classify_county_heuristic(title: str, snippet: str) -> tuple[str, dict[str, int], float]:
    """Cheap heuristic: count county keyword mentions in title+snippet.

    Returns (best_county, counts_dict, confidence).
    """
    blob = (title or "") + " " + (snippet or "")
    counts: dict[str, int] = {}
    for county, kws in COUNTY_KEYWORDS.items():
        n = 0
        for kw in kws:
            n += len(re.findall(re.escape(kw), blob, re.IGNORECASE))
        if n > 0:
            counts[county] = n
    if not counts:
        return "UNKNOWN", {}, 0.0
    ordered = sorted(counts.items(), key=lambda x: -x[1])
    best, n_best = ordered[0]
    n_total = sum(counts.values())
    conf = n_best / n_total if n_total else 0.0
    return best, counts, conf


def classify_with_gemini(title: str, snippet: str) -> tuple[str | None, str]:
    """Use Gemini Flash to classify ambiguous transcripts.

    Returns (county_name, raw_response). county_name None if model unsure.
    """
    from pipelines.llm_clients import gemini_complete
    sys = (
        "You classify Virginia data-center community meeting transcripts by primary "
        "county jurisdiction. Return STRICT JSON: {\"county\": \"<county name>\", "
        "\"confidence\": 0.0-1.0, \"is_va\": true|false}. "
        "Use the canonical Virginia county name (Loudoun, Fairfax, Prince William, "
        "Spotsylvania, Stafford, Frederick, Fauquier, Culpeper, Albemarle, Henrico, "
        "Hanover, Mecklenburg, Goochland, Louisa, Caroline). If meeting is about a "
        "non-Virginia county (West Virginia, Maryland, Georgia, etc.) set is_va=false "
        "and county=\"OUT_OF_VA\". If transcript is too generic to attribute, set "
        "county=\"UNKNOWN\"."
    )
    prompt = (
        f"Title: {title}\n\n"
        f"Transcript excerpt (first 2000 chars):\n---\n{snippet[:2000]}\n---\n\n"
        f"Which Virginia county is this meeting primarily about?"
    )
    raw = gemini_complete(
        os.getenv("GEMINI_FLASH_LITE_MODEL", "gemini-2.5-flash-lite"),
        prompt, system=sys, response_json=True, max_tokens=300,
    )
    try:
        s = raw.strip()
        if s.startswith("```"):
            s = s.split("\n", 1)[1] if "\n" in s else s
            if s.endswith("```"):
                s = s.rsplit("```", 1)[0]
        parsed = json.loads(s)
        return parsed.get("county"), raw
    except Exception:
        return None, raw


def run(apply: bool = False, max_meetings: int = 200) -> dict:
    load_dotenv()
    county_facility = _build_county_facility_map()
    log.info("County->representative facility: %s", county_facility)

    bucket_facility_id = 80  # Yondr Ashburn planned (the catch-all bucket)

    with get_conn() as conn:
        meetings = conn.execute(
            """SELECT m.id, m.title, m.facility_id, substr(m.transcript_text, 1, 2500) AS snippet
               FROM meetings m
               WHERE m.facility_id = ?
                 AND m.transcript_available = 1
                 AND m.transcript_text IS NOT NULL
               ORDER BY m.id""",
            (bucket_facility_id,),
        ).fetchall()
    log.info("Found %d transcripts in catch-all bucket facility_id=%d",
             len(meetings), bucket_facility_id)

    plan: list[dict] = []
    counts_by_target: Counter = Counter()

    for m in meetings[:max_meetings]:
        county, hcounts, conf = classify_county_heuristic(m["title"], m["snippet"])

        # If heuristic confidence is too low OR there's no signal at all, fall back to Gemini.
        used_model = False
        if county == "UNKNOWN" or conf < 0.35:
            mc_county, _ = classify_with_gemini(m["title"], m["snippet"])
            if mc_county:
                county = mc_county
                used_model = True

        if county in ("UNKNOWN", "OUT_OF_VA") or not county:
            plan.append({"meeting_id": m["id"], "title": m["title"][:80],
                         "predicted_county": county, "action": "leave",
                         "heuristic_counts": hcounts, "confidence": conf,
                         "used_model": used_model})
            continue

        target_facility_id = county_facility.get(county)
        if not target_facility_id:
            plan.append({"meeting_id": m["id"], "title": m["title"][:80],
                         "predicted_county": county, "action": "leave_no_target",
                         "heuristic_counts": hcounts, "confidence": conf,
                         "used_model": used_model})
            continue

        if target_facility_id == bucket_facility_id:
            plan.append({"meeting_id": m["id"], "title": m["title"][:80],
                         "predicted_county": county, "action": "leave_same",
                         "heuristic_counts": hcounts, "confidence": conf,
                         "used_model": used_model})
            continue

        plan.append({
            "meeting_id": m["id"],
            "title": m["title"][:80],
            "predicted_county": county,
            "from_facility_id": m["facility_id"],
            "to_facility_id": target_facility_id,
            "action": "reattribute",
            "heuristic_counts": hcounts,
            "confidence": conf,
            "used_model": used_model,
        })
        counts_by_target[target_facility_id] += 1

    # Per task spec: Loudoun-specific transcripts should land on facility 33 (AWS AVA12).
    # If our county_facility map for Loudoun isn't 33, override:
    loudoun_override_id = 33  # AWS AVA12 — the Belmont neighbor + zoning lifecycle bucket
    for p in plan:
        if p.get("action") == "reattribute" and p.get("predicted_county") == "Loudoun":
            p["to_facility_id"] = loudoun_override_id

    # Manual overrides for known mis-classifications discovered in dry-run
    # (Frederick County mentions are usually Frederick, MD — Coalition to Protect
    # Frederick County is a MD advocacy group; we leave those alone)
    MANUAL_LEAVE_IDS = {72, 74, 101}  # Coalition to Protect Frederick (MD)
    # m75 (Data Centers Zoning Ordinance Amendment Community Meeting noon session)
    # is the same Fairfax series as m55/63/66 — title-only confirmed (Carmen Bishop)
    MANUAL_FAIRFAX_IDS = {75}
    # m98 = Supervisor Pamela Yeung (Prince William, not Stafford)
    MANUAL_PWC_IDS = {98}
    fairfax_fid = county_facility.get("Fairfax")
    pwc_fid = county_facility.get("Prince William")

    for p in plan:
        mid = p["meeting_id"]
        if mid in MANUAL_LEAVE_IDS:
            p["action"] = "leave"
            p["predicted_county"] = "OUT_OF_VA"
            p["manual_override"] = "Frederick, MD"
            if "to_facility_id" in p:
                p.pop("to_facility_id")
        elif mid in MANUAL_FAIRFAX_IDS and fairfax_fid:
            p["action"] = "reattribute"
            p["predicted_county"] = "Fairfax"
            p["to_facility_id"] = fairfax_fid
            p["manual_override"] = "Fairfax (same series as m55/63/66)"
        elif mid in MANUAL_PWC_IDS and pwc_fid:
            p["action"] = "reattribute"
            p["predicted_county"] = "Prince William"
            p["to_facility_id"] = pwc_fid
            p["manual_override"] = "Pamela Yeung is PWC supervisor"

    # Per task spec: meeting 39 stays at id=33, meeting 38 stays at id=49. These are
    # already correctly attributed at non-bucket facilities, so the loop above doesn't
    # touch them — but log a note for the report.

    log.info("Plan: %d total", len(plan))
    actions = Counter(p["action"] for p in plan)
    log.info("  Actions: %s", dict(actions))
    log.info("  To-facility distribution: %s", dict(counts_by_target))

    out = {
        "bucket_facility_id": bucket_facility_id,
        "county_to_facility": county_facility,
        "plan": plan,
        "summary": {
            "total": len(plan),
            "actions": dict(actions),
            "to_facility_distribution": dict(counts_by_target),
        },
    }

    cache_dir = Path(__file__).resolve().parent.parent / "data" / "cache" / "granicus_loudoun"
    cache_dir.mkdir(parents=True, exist_ok=True)
    log_path = cache_dir / "reattribution_log.json"
    log_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    log.info("Wrote %s", log_path)

    if not apply:
        log.info("Dry run -- pass --apply to update DB")
        return out

    # Apply: update meetings + concerns to the new facility_id
    updated_meetings = 0
    updated_concerns = 0
    with get_conn() as conn:
        for p in plan:
            if p["action"] != "reattribute":
                continue
            mid = p["meeting_id"]
            new_fid = p["to_facility_id"]
            conn.execute("UPDATE meetings SET facility_id=? WHERE id=?", (new_fid, mid))
            updated_meetings += 1
            cur = conn.execute(
                "UPDATE concerns SET facility_id=? WHERE meeting_id=?",
                (new_fid, mid),
            )
            updated_concerns += cur.rowcount or 0
    log.info("APPLIED: %d meetings, %d concerns re-attributed",
             updated_meetings, updated_concerns)
    out["applied"] = {"meetings_updated": updated_meetings,
                      "concerns_updated": updated_concerns}
    log_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="Actually update the meetings + concerns tables")
    ap.add_argument("--max-meetings", type=int, default=200)
    args = ap.parse_args()
    s = run(apply=args.apply, max_meetings=args.max_meetings)
    print(json.dumps(s["summary"], indent=2))
