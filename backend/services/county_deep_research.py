"""Run Gemini 2.5 Pro w/ google_search grounding to do deep research per county.

For each of the 10 VA counties, asks Gemini Pro to:
  - Pull recent planning-commission + BOS decisions
  - Track active applications + outcomes
  - Identify key advocacy organizations + named officials
  - Surface fiscal data + ratepayer impacts
  - Return inline-cited summary

Saves to county_data.json under `deep_research` key per county.

Run after `gcloud auth application-default login`. Costs ~$0.20 per county
on Vertex AI Gemini 2.5 Pro w/ search grounding = ~$2 total for all 10.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from dotenv import load_dotenv

log = logging.getLogger("county_deep_research")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

COUNTY_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "county_data.json"


SYS_PROMPT = """You are a civic-tech research agent. Given a Virginia county
name, produce a structured deep-research brief covering the data-center policy
environment in that county. Use the google_search tool — find recent (last
18 months) planning-commission meetings, Board of Supervisors votes, news
coverage, advocacy organizations, and fiscal disclosures.

Output exactly 4 sections, each one paragraph (~150 words):

## Recent decisions
What planning-commission + BOS votes have occurred in the last 18 months?
Name specific applications, vote tallies, and dated meetings.

## Active applications
What's currently pending? Operator names, MW estimates, expected vote dates,
the specific commission meeting it'll be heard at.

## Civic engagement entry points
Which advocacy organizations, named local officials, and upcoming public
hearings should a resident contact or attend to participate constructively?
Concrete names + dates.

## Fiscal + ratepayer impacts
What's the documented tax-revenue contribution + ratepayer cost-shift in the
county? Cite specific budget numbers, IRP filings, or county-administrator
statements.

Cite sources inline w/ source names + dates (the tool returns citations
automatically). If you cannot find specific information for a section, say
'No recent decisions / applications found in the search' rather than inventing."""


def run() -> dict:
    load_dotenv()
    os.environ['GCP_REGION'] = os.environ.get('GCP_REGION', 'us-east5')

    from google import genai
    from google.genai import types

    client = genai.Client(
        vertexai=True,
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_REGION", "us-east5"),
    )

    with open(COUNTY_DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    stats = {"researched": 0, "failed": 0, "citations_total": 0}

    for county_name, info in data["counties"].items():
        # Skip if we already have deep_research populated + non-trivial
        if info.get("deep_research") and len(info["deep_research"].get("text", "")) > 500:
            log.info("SKIP %s -- already has deep research", county_name)
            continue

        log.info("Researching: %s County", county_name)
        prompt = (
            f"County: {county_name} County, Virginia.\n"
            f"Active facilities: {info['n_facilities']} ({info['approx_mw']} MW).\n"
            f"Policy stance: {info['active_policy_stance']}.\n"
            f"Annual data-center tax revenue: ${info['tax_revenue_recent_annual_usd']:,}.\n\n"
            f"Run the deep-research procedure per the system instructions."
        )

        try:
            resp = client.models.generate_content(
                model="gemini-2.5-pro",
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYS_PROMPT,
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    max_output_tokens=4096,
                ),
            )
        except Exception as e:
            log.warning("FAIL %s: %s", county_name, str(e)[:200])
            stats["failed"] += 1
            continue

        text = resp.text or ""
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

        info["deep_research"] = {
            "text": text,
            "citations": citations,
            "model": "gemini-2.5-pro + google_search",
        }
        stats["researched"] += 1
        stats["citations_total"] += len(citations)
        log.info("  OK %d chars · %d citations", len(text), len(citations))

    with open(COUNTY_DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    log.info("Saved enriched county_data.json. %s", stats)
    return stats


if __name__ == "__main__":
    s = run()
    print(f"\n{s}")
