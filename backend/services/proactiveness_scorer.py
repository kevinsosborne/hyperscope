"""Score a county data-center ordinance against the Hyperscope Proactiveness Rubric.

Public entry points
-------------------
- ``load_rubric()`` — load and validate ``data/proactiveness_rubric.json``.
- ``score_ordinance(county_name, ordinance_obj, extra_context=...)`` —
  call Gemini 2.5 Pro once per axis (or once for all axes, depending on
  ``per_axis_calls``) and return a structured object the county_ordinance_agent
  can attach to a county's ``ordinances`` block.
- ``compute_composite(axis_scores, rubric)`` — pure-math composite 0-100.

Output shape
------------

.. code-block:: json

   {
     "rubric_version": "1.0",
     "county": "Loudoun",
     "scored_on": "2026-05-16",
     "axes": {
       "discretionary_review": {
         "score": 5,
         "evidence": "March 18 2025 BOS vote eliminated by-right; all new DCs require SE.",
         "suggested_fix": null,
         "sources_cited": ["county_data.json:ordinances.key_event"]
       },
       ...
     },
     "composite_0_100": 78,
     "letter_grade": "B+",
     "headline_strengths": ["..."],
     "headline_gaps": ["..."]
   }

Design notes
------------
- We never paste raw base64/binary into prompts. The ordinance JSON object is
  small structured text; we pass it directly to the LLM.
- When ``GEMINI_API_KEY`` / ``GCP_PROJECT_ID`` is absent, the call falls back
  to a deterministic heuristic scorer based on regex matches against the
  ordinance text — useful for offline dev + tests.
- All axis scores are clamped to 1-5.

"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import pathlib
import re
from typing import Any

log = logging.getLogger(__name__)

RUBRIC_PATH = pathlib.Path(__file__).resolve().parent.parent / "data" / "proactiveness_rubric.json"


# ---------------------------------------------------------------------------
# Rubric loading + composite math
# ---------------------------------------------------------------------------
def load_rubric(path: pathlib.Path | str | None = None) -> dict:
    """Load the proactiveness rubric JSON. Validates weights sum to 100."""
    p = pathlib.Path(path) if path else RUBRIC_PATH
    with p.open("r", encoding="utf-8") as f:
        rubric = json.load(f)
    total = sum(a["weight"] for a in rubric["axes"])
    if total != 100:
        raise ValueError(f"Rubric weights must sum to 100 (got {total}). Update {p}.")
    return rubric


def compute_composite(axis_scores: dict[str, dict], rubric: dict) -> int:
    """Compute the 0-100 composite from per-axis 1-5 scores and rubric weights.

    Formula: composite = sum( (score/5) * weight )  → 0-100.
    """
    composite = 0.0
    for axis in rubric["axes"]:
        a = axis_scores.get(axis["axis_id"])
        if not a:
            continue
        s = max(1, min(5, int(a.get("score", 1))))
        composite += (s / 5.0) * axis["weight"]
    return int(round(composite))


def letter_grade(composite: int) -> str:
    """Map 0-100 composite to a letter grade citizens can read at a glance."""
    if composite >= 90:
        return "A"
    if composite >= 85:
        return "A-"
    if composite >= 80:
        return "B+"
    if composite >= 75:
        return "B"
    if composite >= 70:
        return "B-"
    if composite >= 65:
        return "C+"
    if composite >= 60:
        return "C"
    if composite >= 55:
        return "C-"
    if composite >= 50:
        return "D+"
    if composite >= 40:
        return "D"
    return "F"


# ---------------------------------------------------------------------------
# Gemini scorer
# ---------------------------------------------------------------------------
_SYSTEM = (
    "You are a planning-policy analyst applying the Hyperscope Data-Center "
    "Ordinance Proactiveness Rubric (Virginia v1.0). Anchored to Sierra Club "
    "Virginia, VACo/Loudoun (Mike Turner Oct 2025), and JLARC 2024 primary "
    "sources.\n\n"
    "Rules: (1) Score each axis 1-5 using ONLY evidence from the ordinance "
    "text or county context provided. (2) Quote ordinance section + verbatim "
    "language when possible. (3) If the ordinance is silent on a topic, "
    "score 1 (silent is not 3). (4) Return strict JSON matching the requested "
    "schema. No prose outside JSON. (5) For each axis, propose one concrete "
    "'suggested_fix' the county could adopt to raise the score by one level — "
    "phrased so a citizen could quote it at a public hearing."
)


def _build_prompt(rubric: dict, county_name: str, ordinance_obj: dict,
                  extra_context: str | None = None) -> str:
    axes_block = []
    for axis in rubric["axes"]:
        criteria = "\n".join(
            f"  Level {c['level']}: {c['signal']}"
            for c in axis["criteria_evidence"]
        )
        sources = "\n".join(
            f"  - [{s['id']}] \"{s.get('quote','')[:240]}\""
            for s in axis.get("sources", [])
        )
        axes_block.append(
            f"### Axis `{axis['axis_id']}` — {axis['name']} (weight {axis['weight']})\n"
            f"{axis['description']}\n\n"
            f"Citizen relevance: {axis['citizen_relevance']}\n\n"
            f"Source backing (primary):\n{sources}\n\n"
            f"5-point scale:\n{criteria}\n"
        )
    schema = {
        "axes": {
            "<axis_id>": {
                "score": "<int 1-5>",
                "evidence": "<verbatim quote OR specific factual finding from ordinance>",
                "suggested_fix": "<one concrete ordinance amendment the county could adopt>",
                "sources_cited": ["<source id from rubric, e.g., sierra_local>"]
            }
        },
        "headline_strengths": ["<2-4 short phrases>"],
        "headline_gaps": ["<2-4 short phrases — the most material weaknesses>"]
    }
    return (
        f"County: {county_name}\n\n"
        f"Ordinance JSON (verbatim, from county_data.json):\n"
        f"```json\n{json.dumps(ordinance_obj, indent=2)}\n```\n\n"
        + (f"Additional context (from county wiki / deep-research):\n{extra_context}\n\n" if extra_context else "")
        + "Rubric axes:\n\n"
        + "\n".join(axes_block)
        + "\n\nReturn JSON exactly matching this schema (use the rubric axis_id values as keys):\n"
        + f"```json\n{json.dumps(schema, indent=2)}\n```\n"
    )


def _heuristic_score(rubric: dict, ordinance_obj: dict,
                     extra_context: str = "") -> dict:
    """Offline fallback scorer. Coarse regex/keyword matching against ordinance
    text + context. NEVER use in production — exists so tests + dev runs work
    without GEMINI_API_KEY. Returns same shape as the LLM path.
    """
    blob = (json.dumps(ordinance_obj) + " " + (extra_context or "")).lower()

    def has_any(*keys: str) -> bool:
        return any(k in blob for k in keys)

    def num_within(rx: str, lo: float, hi: float) -> bool:
        for m in re.findall(rx, blob):
            try:
                v = float(m)
                if lo <= v <= hi:
                    return True
            except ValueError:
                continue
        return False

    axes: dict[str, dict] = {}
    # discretionary_review
    if has_any("eliminate by-right", "eliminated by-right", "no by-right",
               "permanently end \"by right\"", "special exception", "special use permit"):
        if has_any("eliminate by-right", "no by-right", "permanently end \"by right\""):
            s = 5
        else:
            s = 4
    elif has_any("overlay", "by-right"):
        s = 2
    else:
        s = 1
    axes["discretionary_review"] = {
        "score": s,
        "evidence": "(heuristic) ordinance language matched against by-right / SUP / SE keywords",
        "suggested_fix": "Eliminate by-right development for all data centers; require SE/SUP with public hearing.",
        "sources_cited": ["sierra_local", "vaco_loudoun"],
    }

    # noise_limits
    if num_within(r"(\d{2,3})\s?d?b?a?\s*at\s*(?:the\s*)?(?:sending\s*)?(?:property|prop)\s*line", 40, 70) or \
       has_any("55 db", "55 dba", "60 dba", "65 dba"):
        s = 4 if "low frequency" in blob or "post-construction" in blob else 3
    elif has_any("noise study", "acoustic"):
        s = 2
    else:
        s = 1
    axes["noise_limits"] = {
        "score": s,
        "evidence": "(heuristic) noise limit + study mentions",
        "suggested_fix": "Adopt 55 dBA at sending property line + low-frequency clause + pre- and post-construction studies.",
        "sources_cited": ["vaco_loudoun", "sierra_local"],
    }

    # setbacks_buffers
    setbacks = [int(m) for m in re.findall(r"(\d{2,4})\s*[-]?ft|(\d{2,4})\s*feet", blob) for x in [m] if x][:0]
    setback_vals = [int(g) for g in re.findall(r"(\d{2,4})\s*(?:ft|feet|foot)", blob)]
    max_setback = max(setback_vals) if setback_vals else 0
    if max_setback >= 1000:
        s = 5
    elif max_setback >= 500:
        s = 4
    elif max_setback >= 200:
        s = 3
    elif max_setback > 0:
        s = 2
    else:
        s = 1
    axes["setbacks_buffers"] = {
        "score": s,
        "evidence": f"(heuristic) max setback distance found in text: {max_setback or 'none'} ft",
        "suggested_fix": "Adopt 500 ft minimum / 1,000 ft preferred setback from residential; 1-mile setback for substations.",
        "sources_cited": ["sierra_local", "vaco_loudoun"],
    }

    # water_disclosure_protection
    if has_any("water impact study", "hydrogeolog", "water cap", "drought priority"):
        s = 4
    elif has_any("water"):
        s = 2
    else:
        s = 1
    axes["water_disclosure_protection"] = {
        "score": s,
        "evidence": "(heuristic) water-disclosure / hydrogeology keywords",
        "suggested_fix": "Require pre-approval water-impact + hydrogeologic studies, quarterly reporting, drought-priority clause, developer-funded water infrastructure.",
        "sources_cited": ["sierra_local", "sierra_unconstrained"],
    }

    # backup_generators
    if has_any("tier iv", "tier 4", "tier-4"):
        s = 4
    elif has_any("backup generator", "diesel generator"):
        s = 2
    else:
        s = 1
    axes["backup_generators"] = {
        "score": s,
        "evidence": "(heuristic) Tier IV / generator mentions",
        "suggested_fix": "Codify Tier IV (or BESS / SCR-equipped gas turbine) generator requirement plus delivery-time restrictions and cumulative-impact disclosure.",
        "sources_cited": ["sierra_local", "vaco_loudoun"],
    }

    # transparency_reporting
    if has_any("annual report", "quarterly report", "post-construction", "mailing radius"):
        s = 4
    elif has_any("public hearing", "comment period", "notice"):
        s = 3
    else:
        s = 1
    axes["transparency_reporting"] = {
        "score": s,
        "evidence": "(heuristic) transparency + reporting keywords",
        "suggested_fix": "Require pre-application community meeting, mandatory MW/water/generator disclosure at submission, annual public operating report.",
        "sources_cited": ["sierra_unconstrained", "sierra_local"],
    }

    # energy_efficiency_renewable
    if has_any("pue", "leed gold", "green globe", "microgrid"):
        s = 4 if has_any("pue") and has_any("leed", "green globe") else 3
    else:
        s = 1
    axes["energy_efficiency_renewable"] = {
        "score": s,
        "evidence": "(heuristic) PUE / LEED / microgrid keywords",
        "suggested_fix": "Adopt PUE ≤ 1.2, LEED Gold (or Green Globe), 50% renewable PPA, microgrid-ready site design.",
        "sources_cited": ["sierra_local", "vaco_loudoun"],
    }

    # ratepayer_protection
    if has_any("cost allocation", "ratepayer", "developer-funded", "developer shall fund", "gs-5"):
        s = 4
    elif has_any("substation", "transmission"):
        s = 2
    else:
        s = 1
    axes["ratepayer_protection"] = {
        "score": s,
        "evidence": "(heuristic) ratepayer / cost-allocation keywords",
        "suggested_fix": "Require written utility commitment that residential ratepayers will not subsidize project-dedicated infrastructure; reference SCC PUR-2024-00046 GS-5 Large-User Rate Class.",
        "sources_cited": ["sierra_unconstrained", "scc_pur_2024_00046"],
    }

    # cumulative_impact
    if has_any("cumulative impact", "build-out study", "buildout study"):
        s = 4
    else:
        s = 1
    axes["cumulative_impact"] = {
        "score": s,
        "evidence": "(heuristic) cumulative-impact keywords",
        "suggested_fix": "Adopt threshold-triggered countywide cumulative-impact study (energy, water, air, traffic) covering all approved + pending facilities.",
        "sources_cited": ["sierra_unconstrained", "jlarc_2024"],
    }

    # decommissioning_bond
    if has_any("decommission") and has_any("bond", "surety", "letter of credit", "escrow"):
        s = 4
    elif has_any("decommission"):
        s = 3
    else:
        s = 1
    axes["decommissioning_bond"] = {
        "score": s,
        "evidence": "(heuristic) decommissioning + bond keywords",
        "suggested_fix": "Require decommissioning plan + posted bond / letter of credit indexed to inflation; define 24-month-vacancy trigger.",
        "sources_cited": ["sierra_local", "sierra_unconstrained"],
    }

    # headline strengths + gaps
    sorted_axes = sorted(axes.items(), key=lambda kv: kv[1]["score"], reverse=True)
    headline_strengths = [
        f"{_axis_name(rubric, k)} (score {v['score']}/5)"
        for k, v in sorted_axes[:3] if v["score"] >= 3
    ] or ["No axis scored above 3/5"]
    headline_gaps = [
        f"{_axis_name(rubric, k)} (score {v['score']}/5)"
        for k, v in sorted_axes[::-1][:3] if v["score"] <= 2
    ] or ["No axis scored below 3/5"]
    return {
        "axes": axes,
        "headline_strengths": headline_strengths,
        "headline_gaps": headline_gaps,
    }


def _axis_name(rubric: dict, axis_id: str) -> str:
    for a in rubric["axes"]:
        if a["axis_id"] == axis_id:
            return a["name"]
    return axis_id


def score_ordinance(county_name: str, ordinance_obj: dict,
                    extra_context: str | None = None,
                    rubric: dict | None = None,
                    max_tokens: int = 6000) -> dict:
    """Score one ordinance JSON object. Returns the structured proactiveness dict.

    Uses Gemini 2.5 Pro via the existing ``pipelines.llm_clients.gemini_complete``
    wrapper when available; falls back to a deterministic heuristic when no API
    key is configured. Either way the return shape is identical.
    """
    rubric = rubric or load_rubric()
    prompt = _build_prompt(rubric, county_name, ordinance_obj, extra_context)
    parsed: dict | None = None

    # Try Gemini Pro via the existing client wrapper. Import lazily so this
    # module is importable in environments where the pipelines package may be
    # under a different layout.
    try:
        from pipelines.llm_clients import gemini_complete  # type: ignore
        raw = gemini_complete(
            model=os.getenv("GEMINI_PRO_MODEL", "gemini-2.5-pro"),
            prompt=prompt,
            system=_SYSTEM,
            response_json=True,
            max_tokens=max_tokens,
        )
        if raw and not raw.startswith("[STUB"):
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                # Strip ``` fences if Gemini wrapped its JSON
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.MULTILINE)
                parsed = json.loads(cleaned)
    except Exception as e:
        log.warning("Gemini scorer unavailable, using heuristic fallback: %s", e)

    if not parsed or "axes" not in parsed:
        parsed = _heuristic_score(rubric, ordinance_obj, extra_context or "")
        scoring_method = "heuristic"
    else:
        scoring_method = "gemini-2.5-pro"
        # Normalize: clamp + fill missing axes
        for axis in rubric["axes"]:
            aid = axis["axis_id"]
            a = parsed["axes"].get(aid)
            if not a:
                parsed["axes"][aid] = {
                    "score": 1,
                    "evidence": "Axis not addressed by model output; defaulted to 1 (silent).",
                    "suggested_fix": "Add an explicit ordinance provision for this axis.",
                    "sources_cited": [],
                }
                continue
            try:
                s = int(a.get("score", 1))
            except (TypeError, ValueError):
                s = 1
            a["score"] = max(1, min(5, s))

    composite = compute_composite(parsed["axes"], rubric)
    return {
        "rubric_version": rubric["_meta"]["version"],
        "county": county_name,
        "scored_on": _dt.date.today().isoformat(),
        "scoring_method": scoring_method,
        "axes": parsed["axes"],
        "composite_0_100": composite,
        "letter_grade": letter_grade(composite),
        "headline_strengths": parsed.get("headline_strengths", []),
        "headline_gaps": parsed.get("headline_gaps", []),
    }


def score_all_counties(county_data: dict, rubric: dict | None = None,
                       only: list[str] | None = None) -> dict[str, dict]:
    """Convenience: score every county in ``county_data.json``. Pass ``only=`` to
    restrict to specific county names. Returns ``{county_name: proactiveness_dict}``.
    """
    rubric = rubric or load_rubric()
    out: dict[str, dict] = {}
    for name, county in county_data.get("counties", {}).items():
        if only and name not in only:
            continue
        ord_obj = county.get("ordinances")
        if not ord_obj:
            continue
        extra = (county.get("summary") or "") + "\n\n" + (
            (county.get("deep_research") or {}).get("text") or ""
        )
        out[name] = score_ordinance(name, ord_obj, extra_context=extra, rubric=rubric)
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
if __name__ == "__main__":  # pragma: no cover
    import argparse

    p = argparse.ArgumentParser(description="Score VA county data-center ordinances.")
    p.add_argument("--counties", nargs="+", default=["Loudoun", "Prince William", "Fauquier"],
                   help="County names to score (must exist in county_data.json).")
    p.add_argument("--county-data",
                   default=str(pathlib.Path(__file__).resolve().parent.parent / "data" / "county_data.json"))
    p.add_argument("--out", default=None,
                   help="If set, write JSON to this path. Otherwise prints to stdout.")
    args = p.parse_args()

    with open(args.county_data, "r", encoding="utf-8") as f:
        cd = json.load(f)
    rubric = load_rubric()
    results = score_all_counties(cd, rubric=rubric, only=args.counties)
    blob = json.dumps(results, indent=2)
    if args.out:
        pathlib.Path(args.out).write_text(blob, encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        print(blob)
