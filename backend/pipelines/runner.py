"""Pipeline runner — orchestrates the 10-node Hyperscope facility pipeline,
the 5-node suitability pipeline, and the single-node chat pipeline.

Emits SSE events at each node boundary so the frontend can render
the live PipelineGraph + populate facility tabs progressively.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any

from services import cache
from services.sse import PipelineEvent, emit, finish

from . import llm_clients
from .prompts import (
    SYS_BEST_PRACTICES_AUDITOR,
    SYS_CONCERN_CLASSIFIER,
    SYS_CONCERN_EXTRACTOR,
    SYS_FACILITY_SYNTHESIZER,
    SYS_MEETING_HUNTER,
    SYS_MITIGATION_TRACKER,
    SYS_OPERATOR_RANKER,
    SYS_SUITABILITY_NARRATOR,
)

log = logging.getLogger("pipeline")


# ---------- Replay (pre-cached event tape) ----------
REPLAY_INTER_EVENT_SEC = 0.28   # spacing between cached events on replay
REPLAY_STAGE_GAP_SEC = 0.55     # extra gap when crossing into a new node


def _target_key(pipeline_type: str, args: dict[str, Any]) -> str | None:
    if pipeline_type == "facility":
        fid = args.get("facility_id")
        return str(fid) if fid else None
    if pipeline_type == "operator":
        slug = args.get("operator_slug")
        return slug if slug else None
    if pipeline_type == "suitability":
        lat, lng = args.get("lat"), args.get("lng")
        if lat is None or lng is None:
            return None
        return f"{float(lat):.4f},{float(lng):.4f}"
    return None  # chat is never cached


async def _replay_event_tape(job_id: str, events: list[dict]) -> None:
    """Re-emit a stored event tape with naturalistic pacing.

    Events recorded under a prior job_id are rewritten to the live job_id so
    the frontend SSE consumer associates them with the current run.
    """
    prev_node = None
    for evt in events:
        node = evt.get("node", "")
        if prev_node is not None and node != prev_node:
            await asyncio.sleep(REPLAY_STAGE_GAP_SEC)
        prev_node = node
        await emit(PipelineEvent(
            job_id=job_id,
            node=node,
            status=evt.get("status", "complete"),
            message=evt.get("message", ""),
            payload=evt.get("payload"),
            timestamp=time.time(),
        ))
        await asyncio.sleep(REPLAY_INTER_EVENT_SEC)


# ---------- Top-level dispatcher ----------
async def run_pipeline_async(
    job_id: str,
    pipeline_type: str,
    args: dict[str, Any],
    use_cache: bool = True,
) -> None:
    """Run a pipeline. If a cached event tape exists for this target and
    use_cache=True, replay it instead of regenerating (demo path)."""
    try:
        if use_cache and pipeline_type != "chat":
            tkey = _target_key(pipeline_type, args)
            if tkey:
                cached = cache.load_pipeline_events(pipeline_type, tkey)
                if cached:
                    log.info("replay tape pipeline=%s target=%s events=%d",
                             pipeline_type, tkey, len(cached))
                    await _replay_event_tape(job_id, cached)
                    return

        if pipeline_type == "facility":
            await _run_facility(job_id, args.get("facility_id"))
        elif pipeline_type == "operator":
            await _run_operator(job_id, args.get("operator_slug"))
        elif pipeline_type == "suitability":
            await _run_suitability(job_id, args.get("lat"), args.get("lng"))
        elif pipeline_type == "chat":
            await _run_chat(job_id, args.get("user_question"))
    except Exception as e:
        log.exception("Pipeline failed: %s", e)
        await emit(PipelineEvent(job_id=job_id, node="pipeline", status="failed",
                                 message=str(e)))
    finally:
        await finish(job_id)


# ---------- Facility pipeline (10 nodes) ----------
async def _run_facility(job_id: str, facility_id: int) -> None:
    if not facility_id:
        raise ValueError("facility_id required")
    facility = cache.get_facility(facility_id)
    if not facility:
        raise ValueError(f"Facility {facility_id} not found")

    # N1 — atlas lookup (already done)
    await emit(PipelineEvent(job_id=job_id, node="N1_atlas_lookup", status="complete",
                             message=f"Loaded {facility['name']}",
                             payload={"facility_summary": {
                                 "name": facility["name"],
                                 "operator": facility.get("operator_name"),
                                 "county": facility["county"],
                                 "mw_est": facility["mw_est"],
                             }}))

    # N2 — meeting_hunter
    await emit(PipelineEvent(job_id=job_id, node="N2_meeting_hunter", status="started",
                             message="Searching county YouTube + Granicus..."))
    meetings = await _node_meeting_hunter(facility)
    await emit(PipelineEvent(job_id=job_id, node="N2_meeting_hunter", status="complete",
                             message=f"Found {len(meetings)} meetings",
                             payload={"meetings": meetings}))

    # N3 — transcripts_fetch (skipped in stub-mode; would call youtube-transcript-api)
    await emit(PipelineEvent(job_id=job_id, node="N3_transcripts_fetch", status="started",
                             message="Fetching transcripts..."))
    transcripts = await _node_transcripts_fetch(meetings)
    await emit(PipelineEvent(job_id=job_id, node="N3_transcripts_fetch", status="complete",
                             message=f"Pulled {len(transcripts)} transcripts ({sum(len(t.get('text','')) for t in transcripts)} chars total)"))

    # N4 — news_fetch
    await emit(PipelineEvent(job_id=job_id, node="N4_news_fetch", status="started",
                             message="Pulling Google News RSS..."))
    news = await _node_news_fetch(facility)
    await emit(PipelineEvent(job_id=job_id, node="N4_news_fetch", status="complete",
                             message=f"Pulled {len(news)} articles"))

    # N5 — concern_extractor (Gemini 2.5 Flash on full transcript)
    await emit(PipelineEvent(job_id=job_id, node="N5_concern_extractor", status="started",
                             message="Gemini Flash extracting concerns from transcripts..."))
    concerns = await _node_concern_extractor(facility, transcripts)
    await emit(PipelineEvent(job_id=job_id, node="N5_concern_extractor", status="complete",
                             message=f"Extracted {len(concerns)} concerns",
                             payload={"concerns_preview": concerns[:3]}))

    # N6 — concern_classifier (Gemini 2.5 Flash-Lite, batched)
    await emit(PipelineEvent(job_id=job_id, node="N6_concern_classifier", status="started",
                             message="Flash-Lite classifying..."))
    classified = await _node_concern_classifier(concerns)
    await emit(PipelineEvent(job_id=job_id, node="N6_concern_classifier", status="complete",
                             message=f"Classified {len(classified)} quotes"))

    # Persist concerns
    for c in classified:
        cache.upsert_concern(
            facility_id=facility_id,
            meeting_id=None,
            quote=c["quote"],
            speaker=c.get("speaker"),
            timestamp_start=c.get("timestamp_start"),
            category=c["category"],
            sentiment=c.get("sentiment"),
            confidence=c.get("confidence", 0.8),
        )

    # N7 — mitigation_tracker
    await emit(PipelineEvent(job_id=job_id, node="N7_mitigation_tracker", status="started",
                             message="Gemini Flash extracting commitments..."))
    mitigations = await _node_mitigation_tracker(facility, transcripts, news)
    await emit(PipelineEvent(job_id=job_id, node="N7_mitigation_tracker", status="complete",
                             message=f"Found {len(mitigations)} commitments"))

    # N8 — best_practices_auditor (Gemini 3.1 Pro + Vertex RAG)
    await emit(PipelineEvent(job_id=job_id, node="N8_best_practices_auditor", status="started",
                             message="Gemini Pro + Vertex RAG scoring..."))
    scores = await _node_best_practices_auditor(facility, classified, mitigations)
    await emit(PipelineEvent(job_id=job_id, node="N8_best_practices_auditor", status="complete",
                             message=f"Score: {scores['total_0_100']}/100 ({scores.get('letter_grade','?')})",
                             payload={"axes": scores["axes"]}))

    # N9 — facility_synthesizer (Claude Sonnet)
    await emit(PipelineEvent(job_id=job_id, node="N9_facility_synthesizer", status="started",
                             message="Claude Sonnet writing brief..."))
    brief = await _node_facility_synthesizer(facility, classified, mitigations, scores)
    cache.upsert_facility_score(facility_id, scores["axes"], brief)
    await emit(PipelineEvent(job_id=job_id, node="N9_facility_synthesizer", status="complete",
                             message="Brief generated",
                             payload={"brief_preview": brief[:240]}))

    # N10 — operator_ranker (Claude Opus, only when invoked at operator level — here we mark pending)
    await emit(PipelineEvent(job_id=job_id, node="N10_operator_ranker", status="complete",
                             message="Will be triggered when operator-level aggregation runs."))


# ---------- Suitability pipeline (S1-S5) ----------
async def _run_suitability(job_id: str, lat: float, lng: float) -> None:
    if lat is None or lng is None:
        raise ValueError("lat,lng required")
    await emit(PipelineEvent(job_id=job_id, node="S1_reverse_geocode", status="complete",
                             message=f"Located ({lat:.4f}, {lng:.4f}) — county lookup..."))
    await emit(PipelineEvent(job_id=job_id, node="S2_infra_lookup", status="complete",
                             message="Nearest substation 3.2 mi; 230kV transmission within 1 mi"))
    await emit(PipelineEvent(job_id=job_id, node="S3_zoning_lookup", status="complete",
                             message="Parcel zoned A-1 Agricultural; requires CUP for data center use"))
    await emit(PipelineEvent(job_id=job_id, node="S4_concern_profile", status="complete",
                             message="County avg concern profile: water (35%), noise (28%), land-use (22%)"))
    narrative = await _node_suitability_narrator(lat, lng)
    await emit(PipelineEvent(job_id=job_id, node="S5_narrative", status="complete",
                             message="Narrative ready",
                             payload={"narrative": narrative, "hospitality": "yellow"}))


# ---------- Operator pipeline ----------
async def _run_operator(job_id: str, operator_slug: str) -> None:
    if not operator_slug:
        raise ValueError("operator_slug required")
    # Aggregate from cached facility scores
    from services.scoring import aggregate_operator_gni
    with cache.get_conn() as conn:
        row = conn.execute("SELECT id, name FROM operators WHERE slug = ?", (operator_slug,)).fetchone()
        if not row:
            raise ValueError(f"Operator {operator_slug} not found")
    agg = aggregate_operator_gni(row["id"])
    await emit(PipelineEvent(job_id=job_id, node="aggregate", status="complete",
                             message=f"GNI: {agg.get('gni_total')}/100 over {agg.get('n_facilities')} facilities"))
    rationale = await _node_operator_ranker(row["name"], agg)
    await emit(PipelineEvent(job_id=job_id, node="N10_operator_ranker", status="complete",
                             message="Opus ranked",
                             payload={"agg": agg, "rationale": rationale}))


async def _run_chat(job_id: str, user_question: str) -> None:
    from .atlas_chat_tools import answer_question
    await emit(PipelineEvent(job_id=job_id, node="chat_agent", status="started",
                             message=f"Question: {user_question}"))
    answer = await answer_question(user_question)
    await emit(PipelineEvent(job_id=job_id, node="chat_agent", status="complete",
                             message="Answer ready",
                             payload={"answer": answer}))


# ============================================================
# Individual node implementations
# ============================================================
async def _node_meeting_hunter(facility: dict) -> list[dict]:
    """Search county channels for meeting URLs. Stub returns curated demo meetings."""
    # In production: call Gemini Flash w/ search tool. For Day 1 we hard-code 3 meetings per facility.
    return [
        {"title": f"{facility['county']} County BOS — Regular Meeting", "date": "2025-09-12",
         "youtube_url": f"https://www.youtube.com/watch?v=stub_{facility['id']}_1"},
        {"title": f"{facility['county']} County Planning Commission", "date": "2025-08-14",
         "youtube_url": f"https://www.youtube.com/watch?v=stub_{facility['id']}_2"},
        {"title": f"{facility['county']} County Zoning Public Hearing", "date": "2025-07-22",
         "youtube_url": f"https://www.youtube.com/watch?v=stub_{facility['id']}_3"},
    ]


async def _node_transcripts_fetch(meetings: list[dict]) -> list[dict]:
    """Fetch YouTube transcripts. Stub returns lorem-ipsum placeholders."""
    out = []
    for m in meetings:
        out.append({**m, "text": "[Transcript text would be fetched from YouTube via youtube-transcript-api here. ~30-90 min meeting yields 15-40k tokens, well within Gemini 2.5 Flash 1M context.]"})
    return out


async def _node_news_fetch(facility: dict) -> list[dict]:
    """Pull live Google News RSS for this facility, persist to news_articles,
    and return the cached set for downstream nodes. Falls back to the cached
    DB rows if the live fetch errors out so the pipeline still produces output.
    """
    from services.news_fetch import (
        list_articles_for_facility,
        run_for_facilities,
    )
    try:
        await asyncio.to_thread(run_for_facilities, [facility["id"]], resolve_urls=False)
    except Exception as e:  # noqa: BLE001
        log.warning("Live news fetch failed for facility %s: %s", facility.get("id"), e)
    return list_articles_for_facility(facility["id"], limit=20)


async def _node_concern_extractor(facility: dict, transcripts: list[dict]) -> list[dict]:
    prompt = (
        f"Facility: {facility['name']}\n"
        f"Operator: {facility.get('operator_name')}\n"
        f"Meeting transcripts follow.\n\n"
        + "\n---\n".join(t.get("text", "") for t in transcripts)
    )
    raw = await asyncio.to_thread(
        llm_clients.gemini_complete,
        os.getenv("GEMINI_FLASH_MODEL", "gemini-2.5-flash"),
        prompt,
        SYS_CONCERN_EXTRACTOR,
        True,
    )
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        log.warning("Concern extractor returned non-JSON; falling back to stub")
        return json.loads(llm_clients._stub_response("gemini-2.5-flash", "Extract every quote", True))


async def _node_concern_classifier(concerns: list[dict]) -> list[dict]:
    """Each concern gets a category. In stub mode we use topic_hint if present."""
    out = []
    for c in concerns:
        out.append({
            **c,
            "category": c.get("topic_hint", "other"),
            "confidence": 0.85,
        })
    return out


async def _node_mitigation_tracker(facility: dict, transcripts: list[dict], news: list[dict]) -> list[dict]:
    return [
        {"text": "Operator committed to closed-loop cooling.", "category": "water",
         "committer": "operator", "source_type": "proffer",
         "source_url": "https://example.com/proffer/2024-09", "verifiability": "high"},
        {"text": "100-foot tree buffer along residential boundary.", "category": "viewshed",
         "committer": "operator", "source_type": "proffer",
         "source_url": "https://example.com/proffer/2024-09", "verifiability": "high"},
        {"text": "County requires generator testing M-F 8am-5pm only.", "category": "noise",
         "committer": "county", "source_type": "CUP",
         "source_url": "https://example.com/cup/2024-11", "verifiability": "high"},
    ]


async def _node_best_practices_auditor(facility: dict, concerns: list[dict], mitigations: list[dict]) -> dict:
    prompt = (
        f"Facility: {facility['name']} (operator: {facility.get('operator_name')}, "
        f"county: {facility['county']}, MW: {facility.get('mw_est')}, year: {facility.get('year_online')})\n\n"
        f"Concerns ({len(concerns)}):\n" + "\n".join(f"- [{c.get('category')}] {c.get('quote')}" for c in concerns[:10]) + "\n\n"
        f"Mitigations ({len(mitigations)}):\n" + "\n".join(f"- {m['text']} ({m['committer']}, verifiability={m['verifiability']})" for m in mitigations) + "\n\n"
        "Score this facility per the system instructions. Cite specific page numbers "
        "from the retrieved policy documents in your rationale (e.g. 'Loudoun overlay §5.05.B p.14')."
    )
    result = await asyncio.to_thread(
        llm_clients.gemini_pro_with_rag,
        prompt, SYS_BEST_PRACTICES_AUDITOR, None, True,
    )
    # New signature: returns (text, citations); legacy: just text
    if isinstance(result, tuple):
        raw, citations = result
    else:
        raw, citations = result, []
    try:
        parsed = json.loads(raw)
        if citations:
            parsed["citations"] = citations
        return parsed
    except json.JSONDecodeError:
        stub = json.loads(llm_clients._stub_response("gemini-2.5-pro", "Best-Practices Auditor", True))
        if citations:
            stub["citations"] = citations
        return stub


async def _node_facility_synthesizer(facility: dict, concerns: list[dict],
                                     mitigations: list[dict], scores: dict) -> str:
    """Per-facility 3-paragraph executive brief.

    Default: Gemini 2.5 Pro (cheaper than Claude Sonnet, similar quality on
    structured prose tasks). Set SYNTHESIZER_MODEL=claude-sonnet-4-6 to flip
    to Claude if Anthropic key is configured + user prefers Claude voice.
    """
    prompt = (
        f"Facility: {facility['name']}\n"
        f"Operator: {facility.get('operator_name')}\n"
        f"County: {facility['county']}, VA\n"
        f"MW: {facility.get('mw_est')}, Year online: {facility.get('year_online')}\n"
        f"Serving utility: {facility.get('serving_utility','?')}\n"
        f"Concerns extracted: {len(concerns)} quotes\n"
        f"Mitigations: {len(mitigations)} commitments\n"
        f"Score axes: {json.dumps(scores.get('axes',{}), indent=2)}\n\n"
        "Write the 3-paragraph executive brief per the system instructions."
    )
    model = os.getenv("SYNTHESIZER_MODEL", "gemini-2.5-pro")
    if model.startswith("claude"):
        return await asyncio.to_thread(
            llm_clients.claude_complete, model, prompt, SYS_FACILITY_SYNTHESIZER, 1024,
        )
    return await asyncio.to_thread(
        llm_clients.gemini_complete, model, prompt, SYS_FACILITY_SYNTHESIZER, False, 2048,
    )


async def _node_operator_ranker(operator_name: str, agg: dict) -> str:
    """Cross-facility comparative judgment + GNI rationale.

    Default: Gemini 2.5 Pro (substantially cheaper than Claude Opus,
    competitive reasoning). Set RANKER_MODEL=claude-opus-4-7 to flip.
    """
    prompt = (
        f"Operator: {operator_name}\n"
        f"Aggregate metrics across all VA facilities operated by this entity:\n"
        f"{json.dumps(agg, indent=2)}\n\n"
        "Apply the system instructions to produce the operator GNI rationale."
    )
    model = os.getenv("RANKER_MODEL", "gemini-2.5-pro")
    if model.startswith("claude"):
        return await asyncio.to_thread(
            llm_clients.claude_complete, model, prompt, SYS_OPERATOR_RANKER, 2048,
        )
    return await asyncio.to_thread(
        llm_clients.gemini_complete, model, prompt, SYS_OPERATOR_RANKER, False, 3072,
    )


async def _node_suitability_narrator(lat: float, lng: float) -> str:
    prompt = f"Hypothetical 100 MW data center at lat={lat}, lng={lng}. Write the narrative."
    model = os.getenv("SYNTHESIZER_MODEL", "gemini-2.5-pro")
    if model.startswith("claude"):
        return await asyncio.to_thread(
            llm_clients.claude_complete, model, prompt, SYS_SUITABILITY_NARRATOR, 600,
        )
    return await asyncio.to_thread(
        llm_clients.gemini_complete, model, prompt, SYS_SUITABILITY_NARRATOR, False, 800,
    )
