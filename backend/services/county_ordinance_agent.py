"""Agent-driven discovery of data-center ordinances per Virginia county.

For each county we ask Gemini 2.5 Pro (with google_search grounding) to:
  1. Find current zoning / overlay / performance-standard ordinances in force.
     Return name, section, adoption date, last amended date, status, link.
  2. Find proposed / draft / under-review ordinances. Return name, stage,
     expected date, link.
  3. Identify a "key event" from the last 24 months (BOS vote, lawsuit,
     public hearing, moratorium etc).
  4. Capture grounding citations (URLs) for verifiability.

Then it asks Gemini to score the county against a six-axis "proactiveness"
rubric (noise, water, setback, transparency, energy efficiency, tax capture).

Results are cached per county to disk so re-runs are free; cache invalidation
is by deletion of the cache file or `force=True`.

Run:
    python -m backend.services.county_ordinance_agent

Costs: ~$0.20 per county on Vertex AI gemini-2.5-pro + search grounding.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

log = logging.getLogger("county_ordinance_agent")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BACKEND_DIR = Path(__file__).resolve().parent.parent
COUNTY_DATA_PATH = BACKEND_DIR / "data" / "county_data.json"
CACHE_DIR = BACKEND_DIR / "data" / "cache" / "ordinance_agent"
RUBRIC_PATH = BACKEND_DIR / "data" / "proactiveness_rubric.json"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# New counties to add — known data-center-relevant per JLARC 2024 + Sierra Club
# ---------------------------------------------------------------------------
NEW_COUNTIES = {
    "Frederick": {
        "slug": "frederick",
        "summary": (
            "Frederick County (Winchester area) sits on the northwestern flank "
            "of the Northern Virginia data-center cluster, with Amazon Web "
            "Services and other operators scouting parcels along the Route 7 "
            "and I-81 corridors. Local opposition has organized around the "
            "Carpers Valley / Lake Frederick proposals and a 2024-2025 "
            "by-right rezoning debate."
        ),
    },
    "Greene": {
        "slug": "greene",
        "summary": (
            "Greene County (Stanardsville area) is a rural Piedmont county "
            "north of Charlottesville exploring data-center zoning amid "
            "broader Route 29 corridor interest. Limited current activity but "
            "the PEC and Sierra Club Virginia Chapter have flagged it as a "
            "high-probability future destination."
        ),
    },
    "Goochland": {
        "slug": "goochland",
        "summary": (
            "Goochland County hosts the Iron Mountain VA-1/VA-2 / DC-1 / "
            "Facebook / Meta campus on West Creek and is a top-five Virginia "
            "data-center cluster by megawatt load. Board of Supervisors has "
            "adopted technology-overlay zoning and is amending performance "
            "standards in response to grid + water concerns."
        ),
    },
    "Hanover": {
        "slug": "hanover",
        "summary": (
            "Hanover County, north of Richmond, has approved multiple major "
            "data-center campuses (QTS, Stack Infrastructure) and is "
            "navigating community opposition around the Ashland and Atlee "
            "corridors. Active rezoning debate as of 2025."
        ),
    },
    "Powhatan": {
        "slug": "powhatan",
        "summary": (
            "Powhatan County, immediately west of Goochland in the Richmond "
            "metro, has seen exploratory data-center inquiries along the "
            "Route 711 / Route 60 corridors. Rural-residential zoning posture "
            "and active Board of Supervisors discussion in 2024-2025."
        ),
    },
    "Charles City": {
        "slug": "charles-city",
        "summary": (
            "Charles City County hosts the Diligent Roxie data-center campus "
            "(Balico LLC, 2,200+ acres approved 2022) — among the largest "
            "by-right approvals in Virginia history. Subsequent BOS turnover "
            "and FOIA fights over the rezoning have made the county a "
            "national case study in data-center governance failures."
        ),
    },
    "King George": {
        "slug": "king-george",
        "summary": (
            "King George County (Dahlgren area) has approved Birchwood Power "
            "and other data-center campuses on rural land near the Potomac. "
            "Active zoning amendment process in 2025."
        ),
    },
    "Culpeper": {
        "slug": "culpeper",
        "summary": (
            "Culpeper County is a fast-rising data-center destination with "
            "the Copper Ridge / Amazon AWS US-East-2 campus expansion and "
            "Vantage Data Centers projects. Board of Supervisors adopted a "
            "data-center technology zone overlay and is tightening standards."
        ),
    },
    "Orange": {
        "slug": "orange",
        "summary": (
            "Orange County, between Culpeper and Spotsylvania on Route 3, "
            "has seen exploratory data-center inquiries and a 2024-2025 "
            "comprehensive plan update considering data-center designations."
        ),
    },
    "Madison": {
        "slug": "madison",
        "summary": (
            "Madison County (rural Piedmont) is on the periphery of the "
            "Culpeper data-center growth zone. Limited activity but Piedmont "
            "Environmental Council has flagged it as a watch-list jurisdiction."
        ),
    },
}

# ---------------------------------------------------------------------------
# Existing hand-curated counties — preserve and tag as verified by hand.
# ---------------------------------------------------------------------------
HAND_CURATED_COUNTIES = {
    "Loudoun", "Prince William", "Fairfax", "Henrico", "Mecklenburg",
    "Spotsylvania", "Fauquier", "Caroline", "Stafford", "Albemarle",
}

# ---------------------------------------------------------------------------
# System prompt — ordinance discovery
# ---------------------------------------------------------------------------
ORD_SYS_PROMPT = """You are a civic-tech research agent. Your job is to find
the data-center ordinance posture of a specific Virginia county, using the
google_search tool to verify against primary sources.

Search ONLY for the named county. Do not return ordinances from other
jurisdictions. Pull primary sources from <county>.gov, .org, planning-commission
minutes, BOS resolutions, and Virginia state agencies.

You MUST return a single JSON object inside ```json fenced code with this
schema (no extra commentary outside the fence):

```json
{
  "existing": [
    {
      "name": "<plain-English ordinance name>",
      "section": "<zoning ordinance section or chapter number>",
      "adopted": "<YYYY-MM-DD or 'unknown'>",
      "amended": "<YYYY-MM-DD or null>",
      "status": "in force | repealed | superseded",
      "link": "<https URL to the actual ordinance text on the county website>",
      "summary": "<one-sentence plain-English description of what the ordinance regulates>"
    }
  ],
  "in_progress": [
    {
      "name": "<draft ordinance or amendment name>",
      "stage": "discussion | draft | planning commission review | BOS public hearing | scheduled vote",
      "expected": "<YYYY-MM or natural-language date>",
      "link": "<https URL>",
      "summary": "<one-sentence description>"
    }
  ],
  "key_event": "<most material vote / hearing / lawsuit in last 24 months — one sentence with date>",
  "source": "<primary URL or document name that anchored your findings>"
}
```

Rules:
- If you cannot find a current ordinance, return an empty list for "existing"
  rather than fabricating one.
- Do NOT fabricate dates. If a date is uncertain, use "unknown" or null.
- Links MUST be real URLs you found via search — never make up a URL.
- If the county has NO data-center-specific ordinance and relies on general
  industrial zoning, return existing=[] and explain that in "key_event".
- Output ONLY the fenced JSON. No prose before or after.
"""

# ---------------------------------------------------------------------------
# System prompt — proactiveness scoring
# ---------------------------------------------------------------------------
PROACT_SYS_PROMPT = """You are a civic-tech analyst scoring a Virginia county's
data-center ordinance posture against six proactiveness axes. Score each axis
from 0 to its max points. Total is the sum.

Rubric (max 100 points):

1. noise_limits (0-20):
   - 0: no noise limit specified
   - 5: relies on generic noise ordinance (not data-center specific)
   - 10: data-center specific dBA limit at property line
   - 15: dBA limit + low-frequency component requirement
   - 20: dBA + low-frequency + night/day differential + enforcement mechanism

2. water_disclosure (0-20):
   - 0: no water disclosure required
   - 5: generic water-use permit only
   - 10: requires water-use estimate at application
   - 15: requires annual water-use reporting
   - 20: requires annual reporting + recycled-water requirement + drought triggers

3. setback_requirements (0-15):
   - 0: no data-center-specific setback
   - 5: setbacks from residential only (<300 ft)
   - 10: setbacks ≥300 ft from residential + buffer trees required
   - 15: tiered setbacks (residential / school / hospital / historic) ≥500 ft

4. transparency_public_hearings (0-15):
   - 0: by-right development, no public hearing required
   - 5: by-right but with administrative posting
   - 10: special-use permit required with single hearing
   - 15: special-use + multiple hearings + traffic / fiscal / utility studies posted publicly

5. energy_efficiency_standards (0-15):
   - 0: no PUE or efficiency standard
   - 5: encourages efficiency in plan / comp plan
   - 10: requires PUE reporting
   - 15: requires PUE ≤1.4 + renewable energy plan

6. tax_benefit_capture (0-15):
   - 0: full state data-center sales-tax exemption with no county capture
   - 5: standard county personal-property tax rate
   - 10: dedicated data-center personal-property tax rate ≥ general industrial
   - 15: dedicated rate + community benefit agreement + revenue-sharing fund

Return a single JSON object in ```json fence:

```json
{
  "total": <0-100>,
  "axes": {
    "noise_limits":              {"score": <int>, "max": 20, "evidence": "<one sentence with citation>"},
    "water_disclosure":          {"score": <int>, "max": 20, "evidence": "<one sentence>"},
    "setback_requirements":      {"score": <int>, "max": 15, "evidence": "<one sentence>"},
    "transparency_public_hearings": {"score": <int>, "max": 15, "evidence": "<one sentence>"},
    "energy_efficiency_standards":  {"score": <int>, "max": 15, "evidence": "<one sentence>"},
    "tax_benefit_capture":       {"score": <int>, "max": 15, "evidence": "<one sentence>"}
  },
  "rationale": "<2-3 sentence summary of the county's overall proactiveness posture>"
}
```

Use google_search to verify before scoring. Be skeptical: if no evidence
of a standard is found, score 0 — do NOT credit a county for things you
cannot verify. Output ONLY the fenced JSON.
"""


# ---------------------------------------------------------------------------
# Core agent
# ---------------------------------------------------------------------------
def _extract_json_block(text: str) -> dict[str, Any] | None:
    """Pull the first ```json ... ``` fenced block, parse it. Tolerant of stray
    prose surrounding the fence and several common LLM JSON malformations."""
    if not text:
        return None
    m = re.search(r"```json\s*(.+?)\s*```", text, re.DOTALL)
    raw = m.group(1) if m else text
    raw = raw.strip()
    if raw.lower().startswith("json\n"):
        raw = raw[5:]

    candidates = [raw]
    # Find the outermost {...}
    m2 = re.search(r"\{.*\}", raw, re.DOTALL)
    if m2:
        candidates.append(m2.group(0))

    for c in candidates:
        try:
            return json.loads(c)
        except json.JSONDecodeError:
            # Try a brace-balanced repair: walk the string counting braces and
            # close any unclosed ones at the end. Handles the "missing closing
            # } before rationale" pattern Gemini sometimes emits.
            try:
                fixed = _balance_braces(c)
                return json.loads(fixed)
            except (json.JSONDecodeError, ValueError):
                continue
    return None


def _balance_braces(s: str) -> str:
    """Walk s; when it ends with unbalanced braces/brackets, append closers."""
    in_string = False
    escape = False
    stack: list[str] = []
    for ch in s:
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch in "{[":
            stack.append(ch)
        elif ch == "}" and stack and stack[-1] == "{":
            stack.pop()
        elif ch == "]" and stack and stack[-1] == "[":
            stack.pop()
    closers = "".join("}" if c == "{" else "]" for c in reversed(stack))
    return s + closers


def _extract_citations(resp) -> list[dict]:
    citations: list[dict] = []
    try:
        cands = resp.candidates or []
        gm = cands[0].grounding_metadata if cands else None
        if gm and getattr(gm, "grounding_chunks", None):
            for ch in gm.grounding_chunks:
                web = getattr(ch, "web", None)
                if web:
                    citations.append({
                        "title": getattr(web, "title", None),
                        "uri": getattr(web, "uri", None),
                    })
    except Exception as e:
        log.debug("Citation extract: %s", e)
    return citations


def discover_ordinances(client, county_name: str) -> dict[str, Any]:
    """Single Gemini call: returns ordinance JSON + citations."""
    from google.genai import types
    slug = county_name.lower().replace(" ", "")
    prompt = (
        f"County: {county_name} County, Virginia.\n\n"
        f"Task: Discover the data-center ordinance posture of this county "
        f"per the system instructions.\n\n"
        f"You MUST use google_search at least 3 times before answering. "
        f"Suggested search queries:\n"
        f"  - \"{county_name} County Virginia data center ordinance\"\n"
        f"  - \"{county_name} County zoning ordinance data center\"\n"
        f"  - \"{county_name} County board of supervisors data center 2024 2025\"\n"
        f"  - \"site:{slug}.gov data center\" or \"site:{slug}county.gov data center\"\n"
        f"  - \"{county_name} County planning commission data center special use permit\"\n\n"
        f"Then return the single fenced JSON block matching the schema. "
        f"If no county-specific data-center ordinance exists, return existing=[] "
        f"and explain in key_event."
    )
    resp = client.models.generate_content(
        model="gemini-2.5-pro",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=ORD_SYS_PROMPT,
            tools=[types.Tool(google_search=types.GoogleSearch())],
            max_output_tokens=4096,
        ),
    )
    text = resp.text or ""
    parsed = _extract_json_block(text) or {
        "existing": [], "in_progress": [], "key_event": "agent_parse_failed",
        "source": "n/a",
    }
    parsed["_raw_text"] = text
    parsed["_citations"] = _extract_citations(resp)
    return parsed


def score_proactiveness(client, county_name: str, ordinance_facts: dict) -> dict[str, Any]:
    """Second Gemini call: score the county against the 6-axis rubric."""
    from google.genai import types
    # Strip raw text + citations from the facts we feed to the scorer
    facts_for_prompt = {k: v for k, v in ordinance_facts.items() if not k.startswith("_")}
    prompt = (
        f"County: {county_name} County, Virginia.\n\n"
        f"Discovered ordinance facts (you may search to verify or supplement):\n"
        f"{json.dumps(facts_for_prompt, indent=2)}\n\n"
        f"Score this county against the six-axis proactiveness rubric per "
        f"the system instructions. Output ONLY the fenced JSON."
    )
    resp = client.models.generate_content(
        model="gemini-2.5-pro",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=PROACT_SYS_PROMPT,
            tools=[types.Tool(google_search=types.GoogleSearch())],
            max_output_tokens=3072,
        ),
    )
    text = resp.text or ""
    parsed = _extract_json_block(text) or {
        "total": 0, "axes": {}, "rationale": "agent_parse_failed",
    }
    parsed["_raw_text"] = text
    parsed["_citations"] = _extract_citations(resp)
    return parsed


def _cache_path(slug: str) -> Path:
    return CACHE_DIR / f"{slug}.json"


def run_county(client, county_name: str, slug: str, *, force: bool = False) -> dict[str, Any]:
    cache_path = _cache_path(slug)
    if cache_path.exists() and not force:
        log.info("CACHE HIT %s", county_name)
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f)

    log.info("Running ordinance agent: %s County", county_name)
    t0 = time.time()
    ordinances = discover_ordinances(client, county_name)
    log.info("  ordinances OK (%d existing / %d in_progress, %d citations) %.1fs",
             len(ordinances.get("existing") or []),
             len(ordinances.get("in_progress") or []),
             len(ordinances.get("_citations") or []),
             time.time() - t0)

    t1 = time.time()
    proactiveness = score_proactiveness(client, county_name, ordinances)
    log.info("  proactiveness OK (total=%s, %d citations) %.1fs",
             proactiveness.get("total"),
             len(proactiveness.get("_citations") or []),
             time.time() - t1)

    result = {
        "county": county_name,
        "slug": slug,
        "agent_run_at": datetime.now(timezone.utc).isoformat(),
        "model": "gemini-2.5-pro + google_search",
        "ordinances": {
            "existing": ordinances.get("existing", []) or [],
            "in_progress": ordinances.get("in_progress", []) or [],
            "key_event": ordinances.get("key_event"),
            "source": ordinances.get("source"),
            "_citations": ordinances.get("_citations", []),
            "_raw_text": ordinances.get("_raw_text", ""),
        },
        "proactiveness": {
            "total": proactiveness.get("total", 0),
            "axes": proactiveness.get("axes", {}),
            "rationale": proactiveness.get("rationale", ""),
            "_citations": proactiveness.get("_citations", []),
            "_raw_text": proactiveness.get("_raw_text", ""),
        },
    }
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    return result


# ---------------------------------------------------------------------------
# County-data merge
# ---------------------------------------------------------------------------
def _stub_county_record(name: str, info: dict) -> dict:
    """Build a minimal county record for a newly-added county. Real data
    (facilities, tax revenue) will fall in from elsewhere; we only populate
    the fields needed for the ordinance + scoring view."""
    return {
        "slug": info["slug"],
        "tax_revenue_recent_annual_usd": None,
        "tax_revenue_year": None,
        "tax_share_of_county_revenue_pct": None,
        "n_facilities": 0,
        "approx_mw": 0,
        "active_policy_stance": "monitoring",
        "key_supervisors": [],
        "summary": info["summary"],
        "wiki": "",
        "_added_by": "ordinance_agent_2026-05-16",
    }


def merge_into_county_data(agent_results: dict[str, dict]) -> None:
    with open(COUNTY_DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    counties = data["counties"]

    # 1. Ensure new counties exist as records
    for name, info in NEW_COUNTIES.items():
        if name not in counties:
            counties[name] = _stub_county_record(name, info)
            log.info("Added new county record: %s", name)

    # 2. Merge ordinance + proactiveness for every county that ran
    for name, result in agent_results.items():
        rec = counties.get(name)
        if not rec:
            log.warning("Skipping merge for %s — not in county_data", name)
            continue

        # Ordinances: preserve hand-curated existing for the 10 known counties
        # — but always add the agent's findings under an "_agent" sub-key,
        # and add a verified_by tag to the canonical ordinances block.
        agent_ord = result["ordinances"]
        if name in HAND_CURATED_COUNTIES:
            existing_ord = rec.get("ordinances", {})
            # Keep the hand-curated existing[] and in_progress[]; tag them.
            existing_ord["verified_by"] = "hand_curated"
            existing_ord["_agent"] = {
                "existing": agent_ord.get("existing", []),
                "in_progress": agent_ord.get("in_progress", []),
                "key_event": agent_ord.get("key_event"),
                "source": agent_ord.get("source"),
                "_citations": agent_ord.get("_citations", []),
                "agent_run_at": result["agent_run_at"],
            }
            rec["ordinances"] = existing_ord
        else:
            rec["ordinances"] = {
                "existing": agent_ord.get("existing", []),
                "in_progress": agent_ord.get("in_progress", []),
                "key_event": agent_ord.get("key_event"),
                "source": agent_ord.get("source"),
                "_citations": agent_ord.get("_citations", []),
                "verified_by": "agent_2026-05-16",
                "agent_run_at": result["agent_run_at"],
            }

        # Proactiveness: always overwrite with the latest agent result
        rec["proactiveness"] = {
            "total": result["proactiveness"]["total"],
            "axes": result["proactiveness"]["axes"],
            "rationale": result["proactiveness"]["rationale"],
            "_citations": result["proactiveness"]["_citations"],
            "verified_by": "agent_2026-05-16",
            "agent_run_at": result["agent_run_at"],
        }

    # 3. Bump _meta
    data.setdefault("_meta", {})
    data["_meta"]["last_ordinance_agent_run"] = datetime.now(timezone.utc).isoformat()
    data["_meta"]["ordinance_agent_model"] = "gemini-2.5-pro + google_search"

    with open(COUNTY_DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    log.info("Merged %d agent results into county_data.json", len(agent_results))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def get_client():
    load_dotenv(BACKEND_DIR / ".env")
    from google import genai
    return genai.Client(
        vertexai=True,
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_REGION", "us-east5"),
    )


def run(counties: list[str] | None = None, *, force: bool = False) -> dict[str, Any]:
    """Run the agent over the named counties (or all if None). Returns a
    summary dict."""
    client = get_client()

    # Load county_data so we know existing slugs
    with open(COUNTY_DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Build target list
    if counties is None:
        target_names = list(data["counties"].keys()) + [
            n for n in NEW_COUNTIES.keys() if n not in data["counties"]
        ]
    else:
        target_names = counties

    slugs = {}
    for name in target_names:
        if name in data["counties"]:
            slugs[name] = data["counties"][name]["slug"]
        elif name in NEW_COUNTIES:
            slugs[name] = NEW_COUNTIES[name]["slug"]
        else:
            slugs[name] = name.lower().replace(" ", "-")

    results: dict[str, dict] = {}
    failures: list[tuple[str, str]] = []
    for name in target_names:
        slug = slugs[name]
        try:
            results[name] = run_county(client, name, slug, force=force)
        except Exception as e:
            log.error("FAIL %s: %s", name, str(e)[:300])
            failures.append((name, str(e)[:300]))

    merge_into_county_data(results)

    # Final report
    totals = [r["proactiveness"]["total"] for r in results.values()
              if isinstance(r["proactiveness"].get("total"), (int, float))]
    avg = sum(totals) / len(totals) if totals else 0
    top5 = sorted(
        ((n, r["proactiveness"]["total"], len(r["proactiveness"].get("_citations") or []) +
          len(r["ordinances"].get("_citations") or []))
         for n, r in results.items()),
        key=lambda t: t[1] or 0,
        reverse=True,
    )[:5]

    report = {
        "county_count": len(results),
        "avg_proactiveness": round(avg, 1),
        "top5_most_proactive": [
            {"county": n, "score": s, "citations": c} for n, s, c in top5
        ],
        "failures": failures,
        "citations_per_county": {
            n: (len(r["ordinances"].get("_citations") or []) +
                len(r["proactiveness"].get("_citations") or []))
            for n, r in results.items()
        },
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--county", action="append",
                        help="Run only the named county (repeatable). Defaults to all.")
    parser.add_argument("--force", action="store_true",
                        help="Ignore cache and re-run.")
    args = parser.parse_args()

    report = run(counties=args.county, force=args.force)
    print("\n" + "=" * 60)
    print("ORDINANCE AGENT FINAL REPORT")
    print("=" * 60)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
