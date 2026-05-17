"""Hyperscope FastAPI app.

Endpoints:
- GET  /atlas                              — all facilities (cached)
- GET  /atlas/operators                    — operator leaderboard (with optional weight re-rank)
- GET  /facility/{id}                      — facility detail (cache; live pipeline run if missing)
- POST /pipeline/run/{type}                — trigger a pipeline run, returns job_id
- GET  /pipeline/stream/{job_id}           — SSE stream of node progress
- POST /atlas/query                        — structured atlas query for Atlas Chat agent
- GET  /healthz
"""
from __future__ import annotations

import asyncio
import os
from typing import Annotated

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from services import cache, scoring, sse

load_dotenv()

app = FastAPI(title="Hyperscope API", version="0.1.0")

# Allow Vercel + local dev. Tighten for production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# ---------- Models ----------
class PipelineRunRequest(BaseModel):
    facility_id: int | None = None
    operator_slug: str | None = None
    lat: float | None = None
    lng: float | None = None
    user_question: str | None = None


class WeightOverride(BaseModel):
    community_concerns: float = 0.25
    mitigations: float = 0.25
    best_practices_alignment: float = 0.25
    transparency: float = 0.25


# ---------- Startup ----------
@app.on_event("startup")
async def startup() -> None:
    cache.init_db()


# ---------- Endpoints ----------
@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True, "version": app.version}


@app.get("/admin/quota")
async def quota_status() -> dict:
    """Public view of today's YouTube Data API quota usage.

    Free tier cap: 10,000 units/day; we self-enforce a 9,000-unit ceiling
    with 1,000 units of safety margin.
    """
    from services.youtube_discovery import get_quota_status
    return get_quota_status()


@app.get("/atlas")
async def get_atlas(
    operator: str | None = None,
    county: str | None = None,
    year_max: int | None = None,
) -> dict:
    filters = {"operator_slug": operator, "county": county, "year_max": year_max}
    return {"facilities": cache.list_facilities({k: v for k, v in filters.items() if v})}


@app.get("/county/{slug}")
async def get_county(slug: str) -> dict:
    """County detail: wiki + tax revenue + benefits + facilities + active concerns +
    top verbatim quotes + aggregated operator commitments."""
    import json as _json
    from pathlib import Path
    path = Path(__file__).resolve().parent / "data" / "county_data.json"
    with open(path, "r", encoding="utf-8") as f:
        data = _json.load(f)
    found = None
    found_name = None
    for name, info in data["counties"].items():
        if info["slug"] == slug.lower():
            found = info
            found_name = name
            break
    if not found:
        raise HTTPException(status_code=404, detail="County not found")

    with cache.get_conn() as conn:
        facilities = conn.execute(
            """SELECT f.id, f.name, f.mw_est, f.year_online, o.name AS operator_name,
                      o.slug AS operator_slug, o.color_hex,
                      s.total_score, s.letter_grade,
                      (SELECT COUNT(*) FROM concerns WHERE facility_id = f.id) AS n_concerns
               FROM facilities f JOIN operators o ON o.id = f.operator_id
               LEFT JOIN facility_scores s ON s.facility_id = f.id
               WHERE f.county = ?
               ORDER BY f.mw_est DESC NULLS LAST""",
            (found_name,),
        ).fetchall()
        top_concerns_by_category = [
            dict(r) for r in conn.execute(
                """SELECT c.category, COUNT(*) AS n
                   FROM concerns c JOIN facilities f ON f.id = c.facility_id
                   WHERE f.county = ? GROUP BY c.category ORDER BY n DESC""",
                (found_name,),
            ).fetchall()
        ]
        # Top 8 most-sentiment-negative verbatim quotes county-wide
        top_concerns_verbatim = [
            dict(r) for r in conn.execute(
                """SELECT c.id, c.quote, c.speaker, c.category, c.timestamp_start,
                          f.id AS facility_id, f.name AS facility_name,
                          o.name AS operator_name, o.color_hex,
                          m.title AS meeting_title, m.meeting_date, m.youtube_url
                   FROM concerns c
                   JOIN facilities f ON f.id = c.facility_id
                   LEFT JOIN operators o ON o.id = f.operator_id
                   LEFT JOIN meetings m ON m.id = c.meeting_id
                   WHERE f.county = ?
                   ORDER BY c.sentiment ASC NULLS LAST, LENGTH(c.quote) DESC
                   LIMIT 8""",
                (found_name,),
            ).fetchall()
        ]
        # All operator commitments for the county, ordered by verifiability
        commitments = [
            dict(r) for r in conn.execute(
                """SELECT m.id, m.text, m.category, m.committer, m.source_type,
                          m.source_url, m.source_date, m.verifiability,
                          f.id AS facility_id, f.name AS facility_name,
                          o.name AS operator_name, o.color_hex
                   FROM mitigations m
                   JOIN facilities f ON f.id = m.facility_id
                   LEFT JOIN operators o ON o.id = f.operator_id
                   WHERE f.county = ?
                   ORDER BY CASE m.verifiability WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
                            m.source_date DESC NULLS LAST""",
                (found_name,),
            ).fetchall()
        ]
    return {
        "name": found_name,
        **found,
        "facilities": [dict(r) for r in facilities],
        "concerns_by_category": top_concerns_by_category,
        "top_concerns_verbatim": top_concerns_verbatim,
        "commitments": commitments,
    }


# Slug -> Vertex RAG corpus display_name prefix. Used to filter the
# per-county RAG-grounded sentiment endpoint to only PWC- or Loudoun-tagged
# files. Add new counties here as their evidence ships to the corpus.
COUNTY_RAG_PREFIX = {
    "loudoun": "LOUDOUN_",
    "prince-william": "PWC_",
}


@app.get("/county/{slug}/sentiment")
async def get_county_sentiment(slug: str) -> dict:
    """RAG-grounded sentiment synthesis for a single county.

    Pulls verbatim concerns from SQLite + grounds an LLM synthesis against
    the Vertex RAG corpus filtered to the county-specific display_name
    prefix (PWC_ for Prince William, LOUDOUN_ for Loudoun). Returns:

      - sentiment_summary: 3-paragraph Gemini Pro synthesis w/ citations
      - dominant_categories: top 5 concern categories by volume
      - representative_quotes: 8 most-negative verbatim quotes
      - rag_citations: list of {document, chunk_preview} from grounding
      - facility_count, concern_count, avg_sentiment

    Slug → prefix:
        loudoun         → LOUDOUN_
        prince-william  → PWC_
    """
    import json as _json
    from pathlib import Path

    slug_lower = slug.lower()
    if slug_lower not in COUNTY_RAG_PREFIX:
        raise HTTPException(
            status_code=404,
            detail=f"Sentiment endpoint not configured for slug '{slug}'. "
                   f"Supported: {sorted(COUNTY_RAG_PREFIX.keys())}",
        )
    prefix = COUNTY_RAG_PREFIX[slug_lower]

    # Resolve county display name (e.g. 'Prince William') from county_data.json
    path = Path(__file__).resolve().parent / "data" / "county_data.json"
    with open(path, "r", encoding="utf-8") as f:
        data = _json.load(f)
    county_name = None
    for name, info in data["counties"].items():
        if info["slug"] == slug_lower:
            county_name = name
            break
    if not county_name:
        raise HTTPException(status_code=404, detail="County not found")

    # Pull aggregate sentiment data from SQLite
    with cache.get_conn() as conn:
        agg = conn.execute(
            """SELECT COUNT(DISTINCT f.id) AS facility_count,
                      COUNT(c.id) AS concern_count,
                      AVG(c.sentiment) AS avg_sentiment
               FROM facilities f
               LEFT JOIN concerns c ON c.facility_id = f.id
               WHERE f.county = ?""",
            (county_name,),
        ).fetchone()
        dominant = [
            dict(r) for r in conn.execute(
                """SELECT c.category, COUNT(*) AS n, AVG(c.sentiment) AS avg_sentiment
                   FROM concerns c JOIN facilities f ON f.id = c.facility_id
                   WHERE f.county = ?
                   GROUP BY c.category
                   ORDER BY n DESC
                   LIMIT 5""",
                (county_name,),
            ).fetchall()
        ]
        representative = [
            dict(r) for r in conn.execute(
                """SELECT c.quote, c.speaker, c.category, c.sentiment,
                          f.name AS facility_name, m.title AS meeting_title,
                          m.youtube_url
                   FROM concerns c
                   JOIN facilities f ON f.id = c.facility_id
                   LEFT JOIN meetings m ON m.id = c.meeting_id
                   WHERE f.county = ?
                   ORDER BY c.sentiment ASC NULLS LAST, LENGTH(c.quote) DESC
                   LIMIT 8""",
                (county_name,),
            ).fetchall()
        ]

    # Build the synthesis prompt — Gemini Pro grounded on the Vertex RAG
    # corpus. Filter is by display_name prefix; we instruct the model in the
    # prompt to retrieve from documents tagged with that prefix.
    cat_summary = ", ".join(f"{d['category']} ({d['n']})" for d in dominant)
    quote_block = "\n".join(
        f"- [{q['category']} | {q['speaker'] or 'speaker unknown'} | "
        f"sentiment={q['sentiment']:.2f}]: \"{q['quote'][:280]}\""
        for q in representative
    )
    prompt = (
        f"County: {county_name}, Virginia\n"
        f"Facility count: {agg['facility_count']} | Concern count: {agg['concern_count']}\n"
        f"Average sentiment of concerns: {agg['avg_sentiment'] or 0:.2f}\n"
        f"Dominant categories: {cat_summary}\n\n"
        f"Representative verbatim quotes from BOS / Planning Commission / public hearings:\n"
        f"{quote_block}\n\n"
        f"TASK: Using the verbatim quotes above AND the Vertex RAG corpus "
        f"(filter to documents whose display_name starts with '{prefix}'), "
        f"write a 3-paragraph sentiment synthesis for {county_name} County. "
        f"Para 1: the dominant community concern themes and who's voicing them. "
        f"Para 2: how those concerns map to specific zoning/CPA/proffer documents "
        f"in the corpus (cite document names where relevant). "
        f"Para 3: the policy stance + commitments shaping the response. "
        f"Cite source documents inline by bracketed display_name. Plain prose, "
        f"neutral tone, no editorializing."
    )

    from pipelines.llm_clients import gemini_pro_with_rag
    text, citations = gemini_pro_with_rag(
        prompt,
        system=(
            "You are a civic-record analyst summarizing community sentiment "
            "around data center development in one Virginia county. Use ONLY "
            "verbatim quotes provided AND retrieved corpus snippets. Cite "
            "documents inline. Do not invent quotes."
        ),
        response_json=False,
        max_tokens=2048,
    )

    return {
        "county": county_name,
        "slug": slug_lower,
        "rag_prefix": prefix,
        "facility_count": agg["facility_count"],
        "concern_count": agg["concern_count"],
        "avg_sentiment": agg["avg_sentiment"],
        "dominant_categories": dominant,
        "representative_quotes": representative,
        "sentiment_summary": text,
        "rag_citations": citations,
    }


@app.get("/state/virginia")
async def get_state_virginia() -> dict:
    """Virginia state-level policy block: JLARC, SCC, GA bills, headline stats."""
    import json as _json
    from pathlib import Path
    path = Path(__file__).resolve().parent / "data" / "state_policy.json"
    with open(path, "r", encoding="utf-8") as f:
        return _json.load(f)


@app.get("/state/virginia/why")
async def get_state_virginia_why() -> dict:
    """Deep citizen-facing 'Why Virginia?' brief.

    Generated by Gemini 2.5 Pro on Vertex AI us-east5 with Google Search
    grounding. Layered on top of the hand-curated 12 FACTS in
    frontend/components/WhyVirginia.tsx — goes deeper across 7 themes
    (geography, infrastructure, energy, tax_incentives, regulatory,
    citizen_impact, what_citizens_can_do) with ~33 verified facts.

    Every fact has a URL that was independently verified via Chrome-UA
    httpx probe (or browser-verified for known anti-bot hosts like
    vedp.org and wikipedia). Regenerate via
    backend/scripts/generate_why_virginia_deep.py.
    """
    import json as _json
    from pathlib import Path
    path = Path(__file__).resolve().parent / "data" / "why_virginia_deep.json"
    with open(path, "r", encoding="utf-8") as f:
        return _json.load(f)


@app.get("/state/virginia/energy")
async def get_state_virginia_energy() -> dict:
    """Virginia data-center energy + ratepayer protection.

    Citizen-facing: who pays for the data-center build-out?
    Surfaces SCC GS-5 large-load rate class (Case PUR-2025-00058, eff. 2027),
    JLARC residential bill-impact projections ($14-$37/mo by 2040), PJM 2025/26
    capacity auction signals (DOM zone $444.26/MW-day), Virginia AG Consumer
    Counsel role, and 2026 SB 253 / HB 1393 explicit rate-shift legislation.
    """
    import json as _json
    from pathlib import Path
    path = Path(__file__).resolve().parent / "data" / "energy_ratepayer.json"
    with open(path, "r", encoding="utf-8") as f:
        return _json.load(f)


@app.get("/pipeline/source/{name}")
async def get_pipeline_source(name: str) -> dict:
    """Return the RocketRide .pipe file source for a named pipeline.

    Exposes the actual RocketRide pipeline definition (authored in Antigravity
    IDE) so the frontend Pipeline tab can render a 'View .pipe source' link.
    """
    from pathlib import Path
    name_map = {
        "facility": "hyperscope-facility.pipe",
        "suitability": "hyperscope-suitability.pipe",
        "chat": "hyperscope-atlas-chat.pipe",
    }
    fname = name_map.get(name)
    if not fname:
        raise HTTPException(status_code=404, detail=f"Unknown pipeline: {name}")
    path = Path(__file__).resolve().parent / "pipelines" / fname
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Pipe file missing: {fname}")
    return {
        "name": name,
        "file": fname,
        "source": path.read_text(encoding="utf-8"),
        "repo_path": f"backend/pipelines/{fname}",
        "framework": "RocketRide pipeline (.pipe format)",
        "authoring_env": "Google Antigravity IDE",
    }


@app.get("/atlas/counties")
async def list_counties() -> dict:
    """List all counties w/ wiki snippets + key stats for index page."""
    import json as _json
    from pathlib import Path
    path = Path(__file__).resolve().parent / "data" / "county_data.json"
    with open(path, "r", encoding="utf-8") as f:
        data = _json.load(f)
    out = []
    for name, info in data["counties"].items():
        ordinances = info.get("ordinances") or {}
        out.append({
            "name": name,
            "slug": info["slug"],
            "n_facilities": info["n_facilities"],
            "approx_mw": info["approx_mw"],
            "tax_revenue_recent_annual_usd": info["tax_revenue_recent_annual_usd"],
            "tax_share_of_county_revenue_pct": info["tax_share_of_county_revenue_pct"],
            "active_policy_stance": info["active_policy_stance"],
            "summary": info["summary"],
            "ordinances": {
                "existing_count": len(ordinances.get("existing") or []),
                "in_progress_count": len(ordinances.get("in_progress") or []),
                "key_event": ordinances.get("key_event"),
            },
        })
    out.sort(key=lambda c: -c["approx_mw"])
    return {"counties": out}


@app.get("/operator/{slug}")
async def get_operator(slug: str) -> dict:
    """Operator detail page payload: portfolio + wiki + facilities."""
    with cache.get_conn() as conn:
        op = conn.execute(
            """SELECT o.id, o.name, o.slug, o.color_hex, o.parent_company, o.is_hyperscaler,
                      os.gni_total, os.community_concerns_weighted, os.mitigations_weighted,
                      os.best_practices_weighted, os.transparency_weighted, os.tradeoffs_text,
                      os.rank_rationale, os.n_facilities, os.total_mw, os.wiki_text
               FROM operators o LEFT JOIN operator_scores os ON os.operator_id = o.id
               WHERE o.slug = ?""",
            (slug,),
        ).fetchone()
        if not op:
            raise HTTPException(status_code=404, detail="Operator not found")
        result = dict(op)
        facilities = conn.execute(
            """SELECT f.id, f.name, f.county, f.lat, f.lng, f.mw_est, f.year_online,
                      f.parent_campus, f.serving_utility,
                      s.total_score, s.letter_grade,
                      (SELECT COUNT(*) FROM concerns WHERE facility_id = f.id) AS n_concerns
               FROM facilities f LEFT JOIN facility_scores s ON s.facility_id = f.id
               WHERE f.operator_id = ?
               ORDER BY f.mw_est DESC NULLS LAST""",
            (op["id"],),
        ).fetchall()
        result["facilities"] = [dict(r) for r in facilities]
        result["counties"] = sorted(set(r["county"] for r in facilities))
        return result


@app.get("/atlas/operators")
async def get_operators(
    w_concerns: float = 0.25,
    w_mitig: float = 0.25,
    w_bp: float = 0.25,
    w_transp: float = 0.25,
) -> dict:
    weights = {
        "community_concerns": w_concerns,
        "mitigations": w_mitig,
        "best_practices_alignment": w_bp,
        "transparency": w_transp,
    }
    total = sum(weights.values())
    if abs(total - 1.0) > 0.01:
        # Normalize
        weights = {k: v / total for k, v in weights.items()}
    return {"operators": scoring.reweight_leaderboard(weights)}


@app.get("/facility/{facility_id}")
async def get_facility(facility_id: int) -> dict:
    facility = cache.get_facility(facility_id)
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")
    from services.va_scc_linker import build_regulatory_block
    facility["regulatory"] = build_regulatory_block(facility)
    return facility


@app.get("/facility/{facility_id}/news")
async def get_facility_news(facility_id: int, limit: int = 25) -> dict:
    """Cached Google News articles for a single facility, newest first."""
    facility = cache.get_facility(facility_id)
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")
    from services.news_fetch import list_articles_for_facility
    return {"articles": list_articles_for_facility(facility_id, limit=limit)}


@app.get("/county/{slug}/news")
async def get_county_news(slug: str, limit: int = 25) -> dict:
    """Cached Google News articles for a county (covers all facilities in
    that county plus county-level queries)."""
    import json as _json
    from pathlib import Path
    path = Path(__file__).resolve().parent / "data" / "county_data.json"
    with open(path, "r", encoding="utf-8") as f:
        data = _json.load(f)
    found_name = None
    for name, info in data["counties"].items():
        if info["slug"] == slug.lower():
            found_name = name
            break
    if not found_name:
        raise HTTPException(status_code=404, detail="County not found")
    from services.news_fetch import list_articles_for_county
    return {"county": found_name, "articles": list_articles_for_county(found_name, limit=limit)}


@app.post("/pipeline/run/{pipeline_type}")
async def run_pipeline(pipeline_type: str, req: PipelineRunRequest, live: int = 0) -> dict:
    """Triggers a pipeline run. Returns job_id; client subscribes to /pipeline/stream/{job_id}.

    Query param `live=1` bypasses the cached event tape and forces a fresh
    run that hits the live LLMs (used for demo of un-pre-cached facilities or
    when refreshing data).
    """
    if pipeline_type not in {"facility", "suitability", "operator", "chat"}:
        raise HTTPException(status_code=400, detail=f"Unknown pipeline type: {pipeline_type}")
    job_id = sse.new_job_id()
    # Lazy-import the runner to avoid loading LLM SDKs on every endpoint call.
    from pipelines.runner import run_pipeline_async
    asyncio.create_task(
        run_pipeline_async(job_id, pipeline_type, req.model_dump(), use_cache=(live == 0))
    )
    return {"job_id": job_id, "stream_url": f"/pipeline/stream/{job_id}", "cached": live == 0}


@app.get("/pipeline/stream/{job_id}")
async def stream_pipeline(job_id: str):
    return EventSourceResponse(sse.stream(job_id))


@app.post("/atlas/query")
async def atlas_query(query: dict) -> dict:
    """Structured SQL/concerns/news query — used by Atlas Chat agent's tool calls."""
    from pipelines.atlas_chat_tools import dispatch
    return await dispatch(query)
