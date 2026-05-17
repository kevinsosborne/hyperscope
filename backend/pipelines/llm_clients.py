"""Unified LLM client wrappers w/ stub fallback when API keys are missing.

This lets dev + tests run without keys. When keys are present in .env, real calls go out.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

log = logging.getLogger(__name__)


def _has_gemini() -> bool:
    return bool(os.getenv("GEMINI_API_KEY"))


def _has_anthropic() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def _has_vertex() -> bool:
    """Vertex AI usable if GCP_PROJECT_ID is set. ADC (gcloud auth application-default login)
    OR service-account JSON both work — google-auth picks up either."""
    return bool(os.getenv("GCP_PROJECT_ID"))


def _vertex_client():
    """Construct a Vertex-AI-bound genai.Client. Uses ADC by default."""
    from google import genai
    return genai.Client(
        vertexai=True,
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_REGION", "us-central1"),
    )


# ---------- Gemini (Vertex AI w/ GCP credit OR AI Studio w/ key) ----------
def gemini_complete(model: str, prompt: str, system: str | None = None,
                    response_json: bool = False, max_tokens: int = 4096) -> str:
    """Synchronous Gemini call. Returns text content.

    Prefers Vertex AI when GCP_PROJECT_ID is set (bills against GCP credit + ADC),
    falls back to AI Studio when only GEMINI_API_KEY is set, then stub.
    """
    use_vertex = _has_vertex()
    if not (use_vertex or _has_gemini()):
        log.warning("Neither GCP_PROJECT_ID nor GEMINI_API_KEY set — returning stub for %s", model)
        return _stub_response(model, prompt, response_json)
    try:
        from google import genai
        from google.genai import types
        if use_vertex:
            client = _vertex_client()
        else:
            client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        config = types.GenerateContentConfig(
            system_instruction=system or "",
            max_output_tokens=max_tokens,
            response_mime_type="application/json" if response_json else "text/plain",
        )
        resp = client.models.generate_content(model=model, contents=prompt, config=config)
        return resp.text or ""
    except Exception as e:
        log.error("Gemini call failed: %s", e)
        return _stub_response(model, prompt, response_json)


# ---------- Gemini Pro w/ RAG grounding (Vertex RAG Engine OR AI Studio File Search) ----------
def gemini_pro_with_rag(prompt: str, system: str | None = None,
                       rag_resource: str | None = None, response_json: bool = True,
                       max_tokens: int = 4096) -> tuple[str, list[dict]]:
    """Gemini 2.5 Pro w/ retrieval grounding.

    Path A — Vertex AI RAG Engine: if VERTEX_RAG_CORPUS is set, uses Vertex
    RAG store grounding (bills against GCP credit).
    Path B — AI Studio File Search: if GEMINI_FILE_SEARCH_STORE is set,
    uses File Search tool (requires AI Studio prepay).

    Returns (response_text, citations[]). Citations have {document, page_number,
    chunk_preview, uri}.
    """
    use_vertex = _has_vertex()
    if not (use_vertex or _has_gemini()):
        log.warning("Neither GCP_PROJECT_ID nor GEMINI_API_KEY set")
        return _stub_response("gemini-2.5-pro", prompt, response_json), []
    try:
        from google import genai
        from google.genai import types

        vertex_corpus = rag_resource or os.getenv("VERTEX_RAG_CORPUS")
        file_search_store = os.getenv("GEMINI_FILE_SEARCH_STORE")

        tools = []
        if use_vertex and vertex_corpus:
            client = _vertex_client()
            tools.append(types.Tool(retrieval=types.Retrieval(
                vertex_rag_store=types.VertexRagStore(
                    rag_resources=[types.VertexRagStoreRagResource(rag_corpus=vertex_corpus)]
                )
            )))
        elif file_search_store and _has_gemini():
            client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
            tools.append(types.Tool(
                file_search=types.FileSearch(file_search_store_names=[file_search_store])
            ))
        elif use_vertex:
            # Vertex client w/o RAG corpus configured yet
            client = _vertex_client()
        else:
            client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

        config = types.GenerateContentConfig(
            system_instruction=system or "",
            tools=tools or None,
            max_output_tokens=max_tokens,
            response_mime_type="application/json" if response_json else "text/plain",
        )
        resp = client.models.generate_content(
            model=os.getenv("GEMINI_PRO_MODEL", "gemini-2.5-pro"),
            contents=prompt,
            config=config,
        )

        citations: list[dict] = []
        try:
            gm = getattr(resp, "grounding_metadata", None) or (
                resp.candidates[0].grounding_metadata if resp.candidates else None
            )
            if gm and getattr(gm, "grounding_chunks", None):
                for ch in gm.grounding_chunks:
                    rc = getattr(ch, "retrieved_context", None)
                    if rc:
                        citations.append({
                            "document": getattr(rc, "title", None) or getattr(rc, "uri", None),
                            "page_number": getattr(rc, "page_number", None),
                            "chunk_preview": (getattr(rc, "text", None) or "")[:300],
                            "uri": getattr(rc, "uri", None),
                        })
        except Exception as e:
            log.debug("Citation extract failed: %s", e)

        return resp.text or "", citations
    except Exception as e:
        log.error("Gemini Pro RAG call failed: %s", e)
        return _stub_response("gemini-2.5-pro", prompt, response_json), []


# ---------- Claude (Anthropic) ----------
def claude_complete(model: str, prompt: str, system: str | None = None,
                    max_tokens: int = 2048) -> str:
    if not _has_anthropic():
        log.warning("ANTHROPIC_API_KEY missing — returning stub for model=%s", model)
        return _stub_response(model, prompt, response_json=False)
    try:
        from anthropic import Anthropic
        client = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
        resp = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system or "",
            messages=[{"role": "user", "content": prompt}],
        )
        return resp.content[0].text if resp.content else ""
    except Exception as e:
        log.error("Anthropic call failed: %s", e)
        return _stub_response(model, prompt, response_json=False)


# ---------- Stub responses for dev w/o keys ----------
def _stub_response(model: str, prompt: str, response_json: bool) -> str:
    p = prompt or ""
    if not response_json:
        return f"[STUB {model}] Synthesized response based on prompt of {len(p)} chars. Real LLM call will appear here when API keys are configured."
    # Provide structured stubs depending on which agent's prompt this looks like
    if "Meeting transcripts follow" in p or "Extract every quote" in p or "Concern Extractor" in p[:200]:
        return json.dumps([
            {"quote": "We have not been given clear answers on the water consumption per megawatt-hour.",
             "speaker": "Resident, Supervisor District 3",
             "timestamp_start": 1843,
             "topic_hint": "water",
             "sentiment": -0.7},
            {"quote": "The proposed setback of 75 feet is half what we required last year for the smaller campus.",
             "speaker": "Planning Commissioner",
             "timestamp_start": 2204,
             "topic_hint": "land-use",
             "sentiment": -0.5},
            {"quote": "Diesel generator testing on weekend mornings is unacceptable.",
             "speaker": "Resident, Locust Grove HOA",
             "timestamp_start": 3015,
             "topic_hint": "noise",
             "sentiment": -0.8},
        ])
    if "Classify" in p[:60]:
        return json.dumps([{"quote_id": 0, "category": "water", "confidence_0_to_1": 0.9}])
    if "Score this facility" in p or "Best-Practices Auditor" in p[:200] or "Mitigations (" in p:
        return json.dumps({
            "axes": {
                "community_concerns": {"score": 14, "rationale": "Moderate density of recorded concerns, primarily water + noise.", "key_evidence": ["meeting_3:1843", "meeting_3:3015"]},
                "mitigations":        {"score": 18, "rationale": "Operator committed to closed-loop cooling and 100ft tree buffer.", "key_evidence": ["proffer_2024-09"]},
                "best_practices_alignment": {"score": 16, "rationale": "Meets Loudoun overlay setbacks; falls short on energy mix disclosure.", "retrieved_citations": ["loudoun_overlay_5.05.B.3"]},
                "transparency":       {"score": 11, "rationale": "No public open house held; ESG report does not name this facility specifically.", "key_evidence": []}
            },
            "total_0_100": 59,
            "letter_grade": "C"
        })
    if "executive brief" in p.lower() or "3-paragraph" in p.lower():
        return "[STUB Sonnet brief] This facility, operated by the named operator since the year it came online, sits in the named county on a parcel of approximately the listed acreage. Community discussion of the facility has centered on water consumption, noise from cooling and emergency generators, and questions about transparency around energy mix.\n\nThe operator has publicly committed to closed-loop cooling and a 100-foot tree buffer along the residential boundary, both recorded in the September 2024 proffer document. The county imposed additional conditions requiring weekday-only generator testing.\n\nMeasured against the Loudoun Data Center Overlay and PWC DCOZO performance standards, the facility meets setback and screening requirements but falls short on the energy-mix-disclosure provision recommended by Uptime Institute's 2025 industry guidance."
    if "operator" in p.lower() and "GNI" in p:
        return json.dumps({
            "operator": "Example Operator",
            "gni_total_0_100": 62,
            "axis_weighted": {"community_concerns": 56, "mitigations": 72, "best_practices_alignment": 64, "transparency": 55},
            "tradeoffs": "Strong mitigation track record but consistent transparency gaps; concentrated land-use concerns in newer counties.",
            "rank_rationale": "Sits mid-pack: better than legacy colocators on mitigations but trails hyperscalers on transparency.",
            "best_facility": 1,
            "worst_facility": 7
        })
    return json.dumps({"stub": True, "model": model, "note": "Stub JSON response"})
