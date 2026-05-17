"""Tool implementations for the Atlas Chat agent (Gemini 2.5 Pro w/ Vertex RAG).

Each function is callable directly from FastAPI's /atlas/query endpoint with a JSON body.
The agent itself runs in runner.py:_run_chat.

Architecture (citizen-voice upgrade, 2026-05):
  - User question hits answer_question().
  - A fast Flash classifier tags the question kind: concerns | commitments |
    ordinance | policy | state | facility | operator | unknown.
  - Routing:
      concerns / ordinance / policy / state / commitments / environmental →
          _rag_query() against the Vertex RAG corpus
          (projects/<GCP_PROJECT_ID>/locations/<region>/ragCorpora/<corpus_id>) which contains:
          JLARC 2024 Data Center Study PDF
          134 LOUDOUN_-prefixed PDFs (Loudoun BOS materials, transcripts)
          13 PWC_-prefixed PDFs (PW Digital Gateway CPA staff report, BOS resolutions, proffers)
          + per-county supplemental layer (county_data.json ordinances,
            proactiveness_rubric.json axes) when the question is about
            regulatory compliance / best practices.
      facility / operator / map quant → existing SQL + wiki path.
  - Every answer carries citations: [{document, chunk_preview, score, kind,
    uri, page_number}].
  - Hard rule: if RAG returns no grounding, the agent says so explicitly
    rather than hallucinating an answer.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from services import cache

log = logging.getLogger("atlas_chat_tools")

ALLOWED_TABLES = {"facilities", "operators", "meetings", "concerns",
                  "mitigations", "facility_scores", "operator_scores"}

# ---------- County → RAG display_name prefix map ----------
# Used by _rag_query to instruct the model which document set to prefer.
# The Vertex RAG corpus indexes everything; we filter via system prompt
# rather than a hard metadata filter because the rag SDK doesn't expose a
# display_name prefix filter on retrieval_query at this version.
COUNTY_RAG_PREFIX = {
    "loudoun": "LOUDOUN_",
    "prince william": "PWC_",
    "prince-william": "PWC_",
    "pwc": "PWC_",
}

# ---------- Question classifier categories ----------
QUESTION_KINDS = (
    "concerns",       # citizen sentiment / opposition / what people are saying
    "commitments",    # operator proffers / what AWS/Microsoft committed to
    "ordinance",      # zoning text / DCOZO / overlay / what the ordinance says
    "policy",         # state law / SCC / JLARC / GA bill
    "state",          # state-level statistics / Virginia-wide
    "facility",       # named facility quant lookup
    "operator",       # named operator quant lookup
    "map",            # quantitative counts / rankings / top X
    "unknown",
)


# ============================================================
# Public dispatch entry — used by POST /atlas/query for tool-mode calls
# ============================================================
async def dispatch(query: dict) -> dict:
    tool = query.get("tool")
    args = query.get("args", {})
    if tool == "sql_query":
        return {"result": _sql_query(args.get("query", ""))}
    if tool == "concerns_search":
        return {"result": _concerns_search(**args)}
    if tool == "news_search":
        return {"result": _news_search(args.get("term", ""))}
    if tool == "rag_query":
        return {"result": await _rag_query(
            args.get("query", ""),
            county_filter=args.get("county_filter"),
            include_rubric=args.get("include_rubric", False),
            prefer_va_policy=args.get("prefer_va_policy", False),
            prefer_news=args.get("prefer_news", False),
            prefer_pec_resources=args.get("prefer_pec_resources", False),
        )}
    if tool == "vertex_rag_query":  # legacy alias
        return {"result": await _rag_query(args.get("question", ""))}
    if tool == "wiki_search":
        return {"result": _wiki_search(args.get("entity", ""), args.get("entity_type"))}
    if tool == "classify":
        return {"result": _classify_question(args.get("question", ""))}
    return {"error": f"Unknown tool: {tool}"}


# ============================================================
# SQL / DB-backed tools (unchanged behavior)
# ============================================================
def _sql_query(query: str) -> list[dict]:
    """Execute a SELECT query. Guard against writes."""
    q = (query or "").strip()
    qlow = q.lower()
    if not qlow.startswith("select"):
        return [{"error": "Only SELECT queries allowed."}]
    for forbidden in ("insert", "update", "delete", "drop", "alter", "create", ";--"):
        if forbidden in qlow:
            return [{"error": f"Forbidden keyword: {forbidden}"}]
    for table in ALLOWED_TABLES:
        if table in qlow:
            break
    else:
        return [{"error": "Query must reference an allowed table."}]
    try:
        with cache.get_conn() as conn:
            return [dict(r) for r in conn.execute(q).fetchall()]
    except Exception as e:
        return [{"error": f"SQL error: {e}"}]


def _concerns_search(category: str | None = None,
                     county: str | None = None,
                     operator: str | None = None) -> list[dict]:
    where, params = [], []
    if category:
        where.append("c.category = ?"); params.append(category)
    if county:
        where.append("f.county = ?"); params.append(county)
    if operator:
        where.append("o.slug = ?"); params.append(operator)
    sql = """
        SELECT c.quote, c.speaker, c.category, c.sentiment,
               f.id AS facility_id, f.name AS facility_name,
               o.name AS operator_name, m.youtube_url, c.timestamp_start
        FROM concerns c
        JOIN facilities f ON f.id = c.facility_id
        LEFT JOIN operators o ON o.id = f.operator_id
        LEFT JOIN meetings m ON m.id = c.meeting_id
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY c.sentiment ASC LIMIT 50"
    with cache.get_conn() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _news_search(term: str) -> list[dict]:
    """Search cached news_articles by title / snippet / county / source."""
    if not term:
        return []
    needle = f"%{term.lower()}%"
    with cache.get_conn() as conn:
        try:
            rows = conn.execute(
                """SELECT id, facility_id, county, title, source, url,
                          published_date, snippet, fetched_at
                   FROM news_articles
                   WHERE lower(title) LIKE ? OR lower(snippet) LIKE ?
                      OR lower(county) LIKE ? OR lower(source) LIKE ?
                   ORDER BY (published_date IS NULL), published_date DESC,
                            fetched_at DESC
                   LIMIT 20""",
                (needle, needle, needle, needle),
            ).fetchall()
        except Exception:
            return []
    return [dict(r) for r in rows]


def _wiki_search(entity: str, entity_type: str | None = None) -> list[dict]:
    if not entity or len(entity) < 2:
        return [{"error": "entity arg required (operator name, facility name, county, etc.)"}]
    needle = f"%{entity.lower()}%"
    hits: list[dict] = []
    with cache.get_conn() as conn:
        if entity_type in (None, "operator"):
            for r in conn.execute(
                """SELECT o.id, o.name, o.slug, o.parent_company,
                          os.gni_total, os.n_facilities, os.total_mw,
                          os.tradeoffs_text, os.wiki_text
                   FROM operators o LEFT JOIN operator_scores os ON os.operator_id = o.id
                   WHERE lower(o.name) LIKE ? OR lower(o.slug) LIKE ?
                   LIMIT 5""",
                (needle, needle),
            ).fetchall():
                if r["wiki_text"]:
                    hits.append({
                        "kind": "operator",
                        "id": r["id"], "name": r["name"], "slug": r["slug"],
                        "parent_company": r["parent_company"],
                        "gni_total": r["gni_total"], "n_facilities": r["n_facilities"],
                        "total_mw": r["total_mw"],
                        "tradeoffs": r["tradeoffs_text"],
                        "wiki_text": r["wiki_text"],
                        "link": f"/operator/{r['slug']}",
                    })

        if entity_type in (None, "facility"):
            for r in conn.execute(
                """SELECT f.id, f.name, f.county, f.mw_est, f.year_online,
                          o.name AS operator_name, o.slug AS operator_slug,
                          s.total_score, s.letter_grade, s.brief_text
                   FROM facilities f
                   LEFT JOIN operators o ON o.id = f.operator_id
                   LEFT JOIN facility_scores s ON s.facility_id = f.id
                   WHERE lower(f.name) LIKE ? OR lower(f.county) LIKE ?
                       OR lower(f.parent_campus) LIKE ?
                   LIMIT 8""",
                (needle, needle, needle),
            ).fetchall():
                if r["brief_text"]:
                    hits.append({
                        "kind": "facility",
                        "id": r["id"], "name": r["name"], "county": r["county"],
                        "mw_est": r["mw_est"], "year_online": r["year_online"],
                        "operator": r["operator_name"],
                        "total_score": r["total_score"], "letter_grade": r["letter_grade"],
                        "brief_text": r["brief_text"],
                        "link": f"/?facility={r['id']}",
                    })

    if not hits:
        return [{"error": f"No wiki entries matching '{entity}'."}]
    return hits


# ============================================================
# RAG tool — Vertex AI Gemini 2.5 Pro grounded on the corpus
# ============================================================
async def _rag_query(query: str,
                     county_filter: str | None = None,
                     include_rubric: bool = False,
                     prefer_va_policy: bool = False,
                     prefer_news: bool = False,
                     prefer_pec_resources: bool = False) -> dict:
    """Query the Vertex RAG corpus with optional county filter.

    Args:
        query: natural-language question.
        county_filter: county name or slug. When provided, the system prompt
            instructs the model to prefer documents whose display_name starts
            with the corresponding prefix (LOUDOUN_, PWC_).
        include_rubric: when True, the proactiveness_rubric.json axes
            relevant to the query are injected into the prompt as additional
            grounding for "best-practices" questions (noise, setbacks, water,
            etc.).
        prefer_va_policy: when True (used for policy / state / energy /
            rate / transmission questions), instruct the model to lead with
            documents whose display_name starts with 'VA_POLICY_' or contains
            'jlarc'. These are the authoritative Virginia state-policy
            sources (SCC, PJM, Sierra Club, VACo, Dominion IRP, JLARC, etc.).
        prefer_news: when True (used for concerns / news / facility 'what are
            journalists saying' questions), instruct the model to also lean on
            documents whose display_name starts with 'NEWS_' -- the curated
            high-signal news article corpus (Virginia Mercury, Cardinal News,
            WaPo, Inside Climate News, Data Center Dynamics, Bisnow, etc.).
        prefer_pec_resources: when True (used for policy / state /
            environmental / concerns questions), instruct the model to also
            lean on documents whose display_name starts with 'PEC_RESOURCE_'
            -- the curated set Piedmont Environmental Council shares with
            community leaders and elected officials (JLARC Vol 2, Harvard
            EELP ratepayer-subsidy paper, Li et al. AI water study, Han et
            al. air-emission public-health study, IEEFA Southeast gas
            buildout, VA DEQ air-permit database, Fauquier Times tax-
            revenue analysis, etc.).

    Returns:
        dict {answer, citations: [{document, chunk_preview, page_number, uri,
              kind, score}], county_filter, ordinance_context, rubric_context}.
    """
    q = (query or "").strip()
    if not q:
        return {
            "answer": "I need a question to look up.",
            "citations": [],
            "county_filter": county_filter,
        }

    # Resolve filter prefix
    prefix = None
    if county_filter:
        prefix = COUNTY_RAG_PREFIX.get(county_filter.lower().strip())

    # Pull optional county_data.json ordinance context
    ordinance_context = _load_county_ordinance_context(county_filter)
    # Pull optional proactiveness_rubric.json axis context
    rubric_context = _load_rubric_axes_for_query(q) if include_rubric else []

    # Build the system prompt
    system_lines = [
        "You are AskAtlas, a citizen-voice research agent. Your job is to "
        "answer questions about Virginia data center development using ONLY:",
        "  (a) verbatim text retrieved from the Vertex RAG corpus, and",
        "  (b) the supplementary ordinance + rubric context provided below.",
        "",
        "STRICT RULES:",
        "1. If the corpus does not contain an answer, say so explicitly. Do "
        "   NOT invent quotes, page numbers, or statistics.",
        "2. When you cite a corpus passage, refer to its document by its "
        "   display name (e.g., 'JLARC 2024 Report 598', 'LOUDOUN_2024_BOS_"
        "   Transcript_Mar5', 'PWC_DigitalGateway_CPA_StaffReport', "
        "   'VA_POLICY_scc-virginia-gov_scc-data-center-initiatives-02-2026'). "
        "   Use short bracketed inline citations like [JLARC 2024 §4-2], "
        "   [PWC_DigitalGateway_CPA_StaffReport p.14], or "
        "   [VA_POLICY_pjm-com_2025-2026-base-residual-auction-report].",
        "3. Plain prose. Neutral tone. No editorializing.",
        "4. Length: 2-3 short paragraphs unless the user asks for more.",
    ]
    if prefix:
        system_lines.append(
            f"5. For this question, PREFER documents whose display_name "
            f"starts with '{prefix}'. If the question references topics "
            f"only covered by other documents (e.g., JLARC for state policy "
            f"or VA_POLICY_ for SCC/PJM/energy filings), include those too "
            f"-- but lead with the county-prefixed sources."
        )
    if prefer_va_policy:
        rule_no = 6 if prefix else 5
        system_lines.append(
            f"{rule_no}. For this question (state / policy / energy / rate / "
            "transmission / ratepayer), PREFER documents whose display_name "
            "starts with 'VA_POLICY_' (Virginia state-policy + SCC + PJM + "
            "Sierra Club + VACo + Dominion IRP corpus) or contains 'jlarc' "
            "(JLARC 2024 Data Center Study). These are the authoritative "
            "Virginia state-policy sources. Cite specific dollar figures and "
            "section numbers verbatim. Do not invent statistics."
        )
    if prefer_news:
        rule_no = 5 + int(bool(prefix)) + int(bool(prefer_va_policy))
        system_lines.append(
            f"{rule_no}. For this question (recent reporting / news coverage / "
            "journalist analysis), ALSO include documents whose display_name "
            "starts with 'NEWS_' -- curated high-signal news articles from "
            "Virginia Mercury, Cardinal News, Washington Post, Inside Climate "
            "News, Data Center Dynamics, Bisnow, WTOP, WUSA9, Prince William "
            "Times, InsideNoVa.com, etc. When citing a NEWS_ document, "
            "include the publication name (e.g., 'Virginia Mercury, 2026-05-"
            "10') in your inline citation so the reader knows which outlet "
            "reported the claim. Quote verbatim where possible."
        )
    if prefer_pec_resources:
        rule_no = (5 + int(bool(prefix)) + int(bool(prefer_va_policy))
                   + int(bool(prefer_news)))
        system_lines.append(
            f"{rule_no}. For this question (policy / state / environmental / "
            "ratepayer / concerns), ALSO include documents whose display_name "
            "starts with 'PEC_RESOURCE_' -- the curated set Piedmont "
            "Environmental Council (PEC) shares with community leaders and "
            "elected officials. This includes JLARC Report 598 Vol 2 "
            "(companion to the main 2024 study), Harvard EELP 'Extracting "
            "Profits from the Public' (utility ratepayer subsidies of Big "
            "Tech), Li et al. 'Making AI Less Thirsty' (AI water "
            "footprint), Han et al. 2024 (data-center air-emission public-"
            "health impacts), IEEFA Southeast gas + pipeline buildout, "
            "Virginia DEQ data-center air-permits database, the Fauquier "
            "Times tax-revenue analysis, and Loudoun emission-fight "
            "coverage. Cite by display name and include verbatim figures "
            "where possible (kWh, gallons, NOx tpy, dollars)."
        )
    system = "\n".join(system_lines)

    # Build the user prompt — embed ordinance + rubric context if relevant
    prompt_parts = [f"Question: {q}", ""]
    if ordinance_context:
        prompt_parts.append(
            "--- Local ordinance reference (county_data.json) ---\n"
            + ordinance_context
            + "\n--- end reference ---\n"
        )
    if rubric_context:
        rubric_block = "\n\n".join(
            f"AXIS: {a['name']} (weight {a['weight']})\n"
            f"What it covers: {a['description'][:380]}\n"
            f"Citizen relevance: {a['citizen_relevance'][:240]}"
            for a in rubric_context
        )
        prompt_parts.append(
            "--- Best-practices rubric (proactiveness_rubric.json, "
            "Sierra Club + VACo/Loudoun white paper anchors) ---\n"
            + rubric_block
            + "\n--- end rubric ---\n"
        )
    prompt_parts.append(
        "Now answer the question using the RAG corpus. Cite specific "
        "document display names inline. If the corpus is silent, say so."
    )
    prompt = "\n".join(prompt_parts)

    # Run the call on a thread so the async dispatcher doesn't block
    from pipelines.llm_clients import gemini_pro_with_rag
    try:
        text, raw_citations = await asyncio.to_thread(
            gemini_pro_with_rag,
            prompt,
            system,
            None,         # use VERTEX_RAG_CORPUS from env
            False,        # response_json
            2048,         # max_tokens
        )
    except Exception as e:
        log.exception("RAG query failed: %s", e)
        return {
            "answer": (
                "RAG retrieval failed against the Vertex corpus. The chat "
                "agent is falling back to the SQL + wiki path. Error: "
                f"{type(e).__name__}: {str(e)[:200]}"
            ),
            "citations": [],
            "county_filter": county_filter,
            "error": str(e)[:300],
        }

    # Normalize citations
    citations = _normalize_citations(raw_citations or [], county_prefix=prefix)

    return {
        "answer": (text or "").strip(),
        "citations": citations,
        "county_filter": county_filter,
        "ordinance_context_used": bool(ordinance_context),
        "rubric_context_used": bool(rubric_context),
    }


_RAG_URI_INDEX_CACHE: dict[str, str] | None = None


def _load_rag_uri_index() -> dict[str, str]:
    """Build display_name → source_url index from all RAG upload ledgers.

    Lets us enrich Vertex citations w/ a clickable source URL the user can open.
    """
    global _RAG_URI_INDEX_CACHE
    if _RAG_URI_INDEX_CACHE is not None:
        return _RAG_URI_INDEX_CACHE
    idx: dict[str, str] = {}
    data_dir = Path(__file__).resolve().parent.parent / "data"
    # Try each ledger; tolerate schema variations
    ledgers = [
        ("rag_loudoun_uploads.json", ["pdf_uploads", "transcript_uploads", "uploads"]),
        ("rag_pwc_uploads.json", None),
        ("rag_va_policy_uploads.json", None),
        ("rag_news_uploads.json", None),
    ]
    for fname, list_keys in ledgers:
        p = data_dir / fname
        if not p.exists():
            continue
        try:
            d = json.load(open(p, "r", encoding="utf-8"))
        except Exception:
            continue
        items = []
        if isinstance(d, list):
            items = d
        elif isinstance(d, dict):
            if list_keys:
                for k in list_keys:
                    if k in d and isinstance(d[k], list):
                        items.extend(d[k])
            else:
                items = d.get("uploads") or d.get("items") or []
        for it in items:
            if not isinstance(it, dict):
                continue
            name = it.get("display_name") or it.get("name")
            if not name:
                continue
            # Direct source_url
            url = it.get("source_url") or it.get("url")
            # Nested metadata
            if not url and isinstance(it.get("metadata"), dict):
                url = it["metadata"].get("source_url") or it["metadata"].get("url")
            # Parse from description field
            if not url and isinstance(it.get("description"), str):
                m = re.search(r"https?://[^\s\"']+", it["description"])
                if m:
                    url = m.group(0).rstrip(".,;:")
            if url:
                idx[name] = url
    _RAG_URI_INDEX_CACHE = idx
    return idx


def _normalize_citations(raw: list[dict], county_prefix: str | None = None) -> list[dict]:
    """Add the 'kind' field + best-effort tag every citation.

    kind:
        rag       — retrieved from Vertex RAG corpus
        primary   — verbatim quote we pulled from SQLite concerns
        rubric    — citation back to proactiveness_rubric.json
    """
    uri_index = _load_rag_uri_index()
    out = []
    for c in raw or []:
        doc = c.get("document") or c.get("uri") or "Vertex RAG"
        chunk = (c.get("chunk_preview") or "")[:400]
        # Enrich URI from ledger when missing
        uri = c.get("uri")
        if not uri and isinstance(doc, str):
            uri = uri_index.get(doc)
            if not uri:
                # Strip common path prefixes / suffixes for ledger lookup
                base = doc.split("/")[-1].split(".")[0]
                uri = uri_index.get(base)
        # Drop synthetic / non-HTTP URIs — they 404 in the browser.
        # If a synthetic ledger pointed at "hyperscope://...", remap to a
        # public-facing route on our own site so the user can still verify.
        if uri and not uri.startswith(("http://", "https://")):
            frontend_base = os.environ.get("PUBLIC_FRONTEND_URL", "").rstrip("/")
            if "state_policy" in uri or "energy_ratepayer" in uri or "why_virginia_deep" in uri:
                uri = f"{frontend_base}/why-virginia" if frontend_base else None
            else:
                uri = None
        item = {
            "document": doc,
            "chunk_preview": chunk,
            "page_number": c.get("page_number"),
            "uri": uri,
            "kind": "rag",
            "score": c.get("score"),
        }
        # Heuristic tagging by document prefix
        if isinstance(doc, str):
            if doc.startswith("LOUDOUN_") or doc.startswith("loudoun"):
                item["county_tag"] = "Loudoun"
            elif doc.startswith("PWC_"):
                item["county_tag"] = "Prince William"
            elif doc.startswith("VA_POLICY_"):
                item["doc_tag"] = "VA State Policy"
            elif doc.startswith("NEWS_"):
                item["doc_tag"] = "News Coverage"
                # NEWS_{facility_id_or_county_slug}_{src}-{titleslug}
                # Try to surface county/facility for downstream display.
                m = re.match(r"NEWS_([^_]+)_", doc)
                if m:
                    bucket = m.group(1)
                    if bucket.isdigit():
                        item["facility_id_tag"] = int(bucket)
                    else:
                        item["county_tag"] = bucket.replace("-", " ").title()
            elif doc.startswith("PEC_RESOURCE_"):
                item["doc_tag"] = "PEC Curated Resource"
            elif "jlarc" in doc.lower() or "rpt598" in doc.lower():
                item["doc_tag"] = "JLARC 2024"
        out.append(item)
    return out


# ============================================================
# Context loaders — county_data ordinances + rubric axes
# ============================================================
def _load_county_ordinance_context(county_filter: str | None) -> str:
    """Return a short text block summarizing the county's existing +
    in-progress ordinances, suitable for inlining into a RAG prompt.
    """
    if not county_filter:
        return ""
    path = Path(__file__).resolve().parent.parent / "data" / "county_data.json"
    if not path.exists():
        return ""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return ""

    # Resolve display name from slug/filter
    needle = county_filter.lower().replace("-", " ").strip()
    found_name, found = None, None
    for name, info in data.get("counties", {}).items():
        if info.get("slug", "").lower() == needle or name.lower() == needle:
            found_name, found = name, info
            break
    if not found:
        return ""

    ord_block = found.get("ordinances") or {}
    existing = ord_block.get("existing") or []
    in_progress = ord_block.get("in_progress") or []
    key_event = ord_block.get("key_event")
    lines = [f"County: {found_name}"]
    if found.get("active_policy_stance"):
        lines.append(f"Stance: {found['active_policy_stance']}")
    if existing:
        lines.append("Existing ordinances:")
        for o in existing[:8]:
            lines.append(
                f"  - {o.get('name','?')} ({o.get('section','?')}; "
                f"status={o.get('status','?')}; "
                f"adopted={o.get('adopted','?')}; amended={o.get('amended','?')})"
            )
    if in_progress:
        lines.append("In-progress ordinances:")
        for o in in_progress[:5]:
            lines.append(f"  - {o.get('name','?')} (status={o.get('status','?')})")
    if key_event:
        lines.append(f"Key recent event: {key_event}")
    return "\n".join(lines)


def _load_rubric_axes_for_query(query: str) -> list[dict]:
    """Match a question to relevant proactiveness_rubric axes by keyword.

    Returns 1-4 axis dicts that will be inlined into the RAG prompt so the
    model knows how the citizen-protection rubric defines best practice on
    this dimension.
    """
    path = Path(__file__).resolve().parent.parent / "data" / "proactiveness_rubric.json"
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []

    q = query.lower()
    keywords_to_axis = {
        "noise": "noise_limits",
        "hum": "noise_limits",
        "sound": "noise_limits",
        "dba": "noise_limits",
        "decibel": "noise_limits",
        "setback": "setbacks_buffers",
        "buffer": "setbacks_buffers",
        "distance": "setbacks_buffers",
        "water": "water_disclosure_protection",
        "cooling": "water_disclosure_protection",
        "drought": "water_disclosure_protection",
        "by-right": "discretionary_review",
        "by right": "discretionary_review",
        "special use": "discretionary_review",
        "sup": "discretionary_review",
        "public hearing": "discretionary_review",
        "rate": "rate_protection",
        "ratepayer": "rate_protection",
        "residential rate": "rate_protection",
    }
    matched_ids = []
    for kw, axis_id in keywords_to_axis.items():
        if kw in q and axis_id not in matched_ids:
            matched_ids.append(axis_id)
    if not matched_ids:
        return []
    axes = data.get("axes", [])
    return [a for a in axes if a.get("axis_id") in matched_ids][:4]


# ============================================================
# Question classifier — Flash router
# ============================================================
def _classify_question(question: str) -> dict:
    """Fast classifier: returns {kind, county, operator, facility}.

    Strategy: a small Flash call with a strict JSON-mode prompt, with a
    keyword-rule fallback that runs first (and short-circuits when high
    confidence) so we avoid spending tokens on obvious cases.
    """
    q = (question or "").strip()
    if not q:
        return {"kind": "unknown", "county": None, "operator": None, "facility": None}

    rules = _rule_based_classify(q)
    if rules.get("confident"):
        return rules

    # Optional LLM fallback for ambiguous cases
    try:
        from pipelines.llm_clients import gemini_complete
        prompt = (
            f"Classify this user question about Virginia data centers. "
            f"Pick exactly one kind from: "
            f"concerns | commitments | ordinance | policy | state | "
            f"facility | operator | map | unknown.\n\n"
            f"Question: {q}\n\n"
            "Return JSON: "
            '{"kind": "...", "county": "...", "operator": "...", "facility": "..."}. '
            'Use null for fields that do not apply.'
        )
        raw = gemini_complete(
            model=os.getenv("GEMINI_FLASH_LITE_MODEL", "gemini-2.5-flash-lite"),
            prompt=prompt,
            system="You are a question classifier. Return JSON only.",
            response_json=True,
            max_tokens=200,
        )
        parsed = json.loads(raw)
        if parsed.get("kind") in QUESTION_KINDS:
            # Merge LLM hints back over the rule output
            merged = {**rules, **{k: v for k, v in parsed.items() if v}}
            merged.pop("confident", None)
            return merged
    except Exception as e:
        log.debug("LLM classify fallback failed: %s", e)
    rules.pop("confident", None)
    return rules


def _rule_based_classify(q: str) -> dict:
    """Pure-Python keyword router. Sets confident=True when at least one
    strong category signal is present, otherwise leaves classification
    open for the LLM."""
    ql = q.lower()

    # Entity hints
    KNOWN_OPS = [
        "aws", "amazon", "microsoft", "google", "meta", "equinix",
        "digital realty", "qts", "cyrusone", "aligned", "compass",
        "vantage", "stack", "databank", "iron mountain", "ntt",
        "edgeconnex", "sabey", "cloudhq", "coresite",
    ]
    KNOWN_FACILITIES = [
        "digital gateway", "pageland", "belmont", "manassas", "ashburn",
        "boydton", "fauquier", "warrenton", "spotsylvania",
    ]
    KNOWN_COUNTIES = [
        ("prince william", "Prince William"),
        ("pwc", "Prince William"),
        ("pw digital gateway", "Prince William"),
        ("pw d.g.", "Prince William"),
        ("loudoun", "Loudoun"),
        ("fauquier", "Fauquier"),
        ("fairfax", "Fairfax"),
        ("mecklenburg", "Mecklenburg"),
        ("spotsylvania", "Spotsylvania"),
        ("stafford", "Stafford"),
        ("henrico", "Henrico"),
        ("caroline", "Caroline"),
        ("albemarle", "Albemarle"),
        ("culpeper", "Culpeper"),
        ("goochland", "Goochland"),
        ("powhatan", "Powhatan"),
        ("hanover", "Hanover"),
        ("frederick", "Frederick"),
        ("king george", "King George"),
        ("charles city", "Charles City"),
    ]

    operator = next((o for o in KNOWN_OPS if o in ql), None)
    facility = next((f for f in KNOWN_FACILITIES if f in ql), None)
    county = None
    for needle, display in KNOWN_COUNTIES:
        if needle in ql:
            county = display
            break

    # Category signals
    concerns_words = ("concern", "concerns", "worried", "opposition",
                      "oppose", "complaint", "complaints", "fight",
                      "residents say", "people say", "citizen",
                      "challenged", "challenge", "lawsuit", "environment")
    commitments_words = ("commit", "committed", "commitment", "proffer",
                         "proffered", "promise", "promised", "pledge",
                         "agree", "agreed")
    ordinance_words = ("ordinance", "zoning", "dcozo", "overlay",
                       "setback", "noise", "buffer", "sup", "special use",
                       "by-right", "by right", "decibel", "dba",
                       "cooling", "water cap", "drought")
    # Word-boundary aware containment to avoid hits like "rate" inside "operate".
    def has_word(phrase: str) -> bool:
        return re.search(rf"\b{re.escape(phrase)}\b", ql) is not None

    state_words = ("jlarc", "scc", "general assembly", "rate class",
                   "large-user", "gs-5", "gs5", "rate protection",
                   "residential rate", "statewide", "virginia state",
                   "irp", "pjm", "capacity auction", "auction",
                   "biennial review", "rpm", "load forecast",
                   "unconstrained demand", "dominion irp",
                   "lucas", "spanberger", "sb 253", "hb 1601",
                   "sb 1449", "sb253", "hb1601", "sb1449",
                   # News-coverage / reporting questions about state-policy
                   # topics like rate cases / IRP / PJM auction. Routing
                   # these as 'state' enables the NEWS_ + VA_POLICY_ prefer
                   # paths in answer_question.
                   "rate case", "rate cases")
    # News / reporting / journalism signals -- treat as 'state'-class
    # questions so the rag path is taken AND NEWS_ + VA_POLICY_ docs are
    # prioritized. We keep operator/facility detection above only when no
    # news signal is present.
    news_words = ("reporting", "report on", "latest reporting", "coverage",
                  "journalists", "journalist", "press", "newspaper",
                  "article", "articles", "written about", "wrote about",
                  "say about", "says about", "what does",
                  "virginia mercury", "cardinal news", "washington post",
                  "inside climate news", "data center dynamics",
                  "what's the latest", "any news", "in the news")
    policy_words = ("policy", "regulation", "statute", "transmission",
                    "tax revenue", "rate payer", "ratepayer",
                    "electric bill", "bill go up", "electricity bill",
                    "power bill", "energy bill", "rate increase",
                    "sales tax exemption", "tax exemption",
                    "data center cost", "subsidize")
    map_words = ("how many", "top", "biggest", "largest", "smallest",
                 "rank", "most", "total mw", "count", "by county",
                 "leaderboard")

    kind = "unknown"
    confident = False
    # News-coverage / reporting queries route to 'state' so they go through
    # the RAG path with prefer_news=True. This runs BEFORE the
    # operator/facility entity matchers so a question like "what's the
    # latest reporting on AWS data centers in Virginia" hits the news
    # corpus instead of the wiki path.
    if any(w in ql for w in news_words):
        kind = "state"; confident = True
    elif any(has_word(w) for w in state_words):
        kind = "state"; confident = True
    elif any(has_word(w) for w in ordinance_words):
        kind = "ordinance"; confident = True
    elif any(has_word(w) for w in commitments_words):
        kind = "commitments"; confident = True
    elif any(has_word(w) for w in concerns_words):
        kind = "concerns"; confident = True
    elif any(has_word(w) for w in map_words):
        kind = "map"; confident = True
    elif any(has_word(w) for w in policy_words):
        kind = "policy"; confident = True
    elif operator:
        kind = "operator"; confident = True
    elif facility:
        kind = "facility"; confident = True

    return {
        "kind": kind,
        "county": county,
        "operator": operator,
        "facility": facility,
        "confident": confident,
    }


# ============================================================
# Main agent entry — called by runner._run_chat
# ============================================================
async def answer_question(user_question: str) -> dict:
    """Tool-using chat agent.

    Pipeline:
      1. Classify the question (keyword + Flash fallback).
      2. Route to the appropriate tool(s):
           concerns / ordinance / policy / state / commitments → rag_query
              + (optional) concerns_search for verbatim quote color.
           facility / operator → wiki_search.
           map → sql_query.
      3. Always attach citations.
      4. If RAG fails, gracefully fall back to the SQL/wiki path so the
         demo never goes silent.
    """
    cls = _classify_question(user_question)
    kind = cls.get("kind", "unknown")
    county = cls.get("county")
    operator = cls.get("operator")
    facility = cls.get("facility")

    tool_plan: list[str] = ["classify"]
    results: list[dict] = []
    citations: list[dict] = []

    # ---------- RAG-backed kinds ----------
    if kind in ("concerns", "commitments", "ordinance", "policy", "state"):
        tool_plan.append("rag_query")
        include_rubric = kind in ("ordinance", "policy")
        # For 'state' kind we also pass the county_filter if one was inferred
        # -- so a question like "latest reporting on PW Digital Gateway"
        # gets the PWC + NEWS_prince-william_ retrieval bias rather than a
        # generic statewide pull.
        rag_county = county if kind in (
            "concerns", "commitments", "ordinance", "state") else None
        prefer_va_policy = kind in ("policy", "state")
        # NEWS_ corpus is most useful for concerns ("what are journalists
        # saying / residents complaining about") and for state-level "latest
        # reporting" questions. Also surface news for the open commitments /
        # ordinance kinds since journalists routinely cover those beats.
        prefer_news = kind in ("concerns", "commitments", "state")
        # PEC_RESOURCE_ corpus is the Piedmont Environmental Council
        # curated set (JLARC Vol 2 companion, Harvard EELP ratepayer-
        # subsidy paper, Li/Han AI water + air-emission studies, IEEFA gas
        # buildout, VA DEQ air-permits database, Fauquier Times tax-
        # revenue analysis, Loudoun emission-fight coverage). Surface for
        # policy / state / concerns -- the citizen-voice + environmental +
        # ratepayer-impact lanes that overlap PEC's framing.
        prefer_pec_resources = kind in ("policy", "state", "concerns")
        rag = await _rag_query(
            user_question,
            county_filter=rag_county,
            include_rubric=include_rubric,
            prefer_va_policy=prefer_va_policy,
            prefer_news=prefer_news,
            prefer_pec_resources=prefer_pec_resources,
        )
        if rag.get("citations"):
            citations.extend(rag["citations"])
        results.append({"tool": "rag_query", "kind": kind,
                        "county_filter": rag_county,
                        "answer": rag.get("answer", ""),
                        "result": rag})

        # For citizen-voice questions, also surface verbatim SQL concerns so
        # the answer has color from real BOS quotes.
        if kind == "concerns":
            tool_plan.append("concerns_search")
            cs = _concerns_search(county=county)
            if cs:
                results.append({"tool": "concerns_search",
                                "filter": {"county": county},
                                "result": cs[:6]})
                # Add the top 3 verbatim quotes as primary-source citations
                for c in cs[:3]:
                    citations.append({
                        "document": c.get("facility_name", "BOS transcript"),
                        "chunk_preview": (c.get("quote") or "")[:280],
                        "kind": "primary",
                        "uri": c.get("youtube_url"),
                        "speaker": c.get("speaker"),
                        "category": c.get("category"),
                    })

    # ---------- Facility / operator → wiki ----------
    elif kind in ("facility", "operator"):
        tool_plan.append("wiki_search")
        entity = operator or facility or county
        if entity:
            w = _wiki_search(entity)
            if w and isinstance(w, list) and not w[0].get("error"):
                results.append({"tool": "wiki_search", "entity": entity, "result": w[:3]})
                for hit in w[:2]:
                    citations.append({
                        "document": hit.get("name", entity),
                        "chunk_preview": (hit.get("wiki_text") or hit.get("brief_text") or "")[:280],
                        "kind": "primary",
                        "uri": hit.get("link"),
                    })

    # ---------- Quantitative / map kind ----------
    elif kind == "map":
        tool_plan.append("sql_query")
        q = user_question.lower()
        sql = """SELECT o.name, os.gni_total, os.n_facilities, os.total_mw
                 FROM operators o JOIN operator_scores os ON os.operator_id = o.id
                 ORDER BY os.total_mw DESC LIMIT 10"""
        if "most concerns" in q or "most complaints" in q or "most opposition" in q:
            sql = """SELECT f.name, f.county, o.name AS operator,
                            COUNT(c.id) AS n_concerns
                     FROM facilities f
                     JOIN operators o ON o.id = f.operator_id
                     LEFT JOIN concerns c ON c.facility_id = f.id
                     GROUP BY f.id
                     HAVING n_concerns > 0
                     ORDER BY n_concerns DESC LIMIT 10"""
        elif "by gni" in q or "good neighbor" in q or "rank" in q:
            sql = """SELECT o.name, os.gni_total, os.n_facilities, os.total_mw
                     FROM operators o JOIN operator_scores os ON os.operator_id = o.id
                     ORDER BY os.gni_total DESC LIMIT 10"""
        elif "by county" in q or "counties" in q:
            sql = """SELECT f.county, COUNT(f.id) AS n_facilities, SUM(f.mw_est) AS total_mw
                     FROM facilities f GROUP BY f.county ORDER BY total_mw DESC"""
        results.append({"tool": "sql_query", "query": sql, "result": _sql_query(sql)})

    # ---------- Unknown kind — try RAG anyway, fall back to entity search ----------
    else:
        tool_plan.append("rag_query")
        rag = await _rag_query(user_question, county_filter=county)
        if rag.get("citations"):
            citations.extend(rag["citations"])
        results.append({"tool": "rag_query", "kind": "unknown",
                        "county_filter": county,
                        "answer": rag.get("answer", ""),
                        "result": rag})

    # ---------- Synthesize answer text ----------
    answer = _synthesize_answer(user_question, results, citations, kind)

    # Hard rule: if RAG returned nothing and we have no other results,
    # say so explicitly rather than silently empty.
    if not results:
        answer = (
            "I don't have a grounded answer for that in the corpus. Try "
            "asking about: (a) Loudoun or Prince William ordinances, "
            "(b) JLARC 2024 findings, (c) a named operator (AWS, "
            "Microsoft, Google, Equinix...), or (d) a quantity (top MW, "
            "facility count)."
        )

    return {
        "question": user_question,
        "answer": answer,
        "tool_plan": tool_plan,
        "kind": kind,
        "county": county,
        "operator": operator,
        "facility": facility,
        "citations": citations,
        "results": results,
    }


def _synthesize_answer(question: str, results: list[dict],
                       citations: list[dict], kind: str) -> str:
    """Build a Markdown answer.

    For RAG kinds, the model's own text is the answer body (already
    cites inline). For wiki/SQL kinds we render structured bullets so the
    response is clickable.
    """
    # RAG path: lead with the model text, append a citations summary
    rag_blocks = [b for b in results if b.get("tool") == "rag_query"]
    if rag_blocks:
        primary = rag_blocks[0]
        ans = (primary.get("answer") or "").strip()
        if not ans:
            ans = (
                "The Vertex RAG corpus did not return a grounded answer for "
                "this question. Try rephrasing, or ask about a specific "
                "document (JLARC 2024, Loudoun BOS transcript, PWC Digital "
                "Gateway CPA staff report)."
            )
        # Append concerns_search color if available
        cs_blocks = [b for b in results if b.get("tool") == "concerns_search"]
        if cs_blocks:
            quotes = cs_blocks[0].get("result", [])
            if quotes:
                ans += "\n\n**Verbatim citizen quotes (from BOS transcripts):**"
                for c in quotes[:3]:
                    speaker = c.get("speaker") or "speaker unknown"
                    quote = (c.get("quote") or "")[:240]
                    cat = c.get("category", "?")
                    ans += f"\n- _{speaker}_ [{cat}]: \"{quote}\""
        return ans

    # Wiki path
    wiki_blocks = [b for b in results if b.get("tool") == "wiki_search"]
    if wiki_blocks:
        parts: list[str] = []
        for hit in wiki_blocks[0].get("result", [])[:2]:
            if hit.get("kind") == "operator":
                parts.append(
                    f"**[{hit['name']}]({hit['link']})** — GNI "
                    f"{hit.get('gni_total', '?')} · "
                    f"{hit.get('n_facilities', 0)} facilities · "
                    f"{hit.get('total_mw', 0):.0f} MW\n\n"
                    f"{hit['wiki_text'][:800]}"
                    f"{'...' if len(hit['wiki_text']) > 800 else ''}"
                )
            elif hit.get("kind") == "facility":
                parts.append(
                    f"**[{hit['name']}](/?facility={hit['id']})** "
                    f"({hit['operator']}) · {hit['county']} County · "
                    f"{hit.get('mw_est', '?')} MW · "
                    f"Score {hit.get('total_score', '?')}/"
                    f"{hit.get('letter_grade', '?')}\n\n"
                    f"{hit['brief_text'][:600]}"
                    f"{'...' if len(hit['brief_text']) > 600 else ''}"
                )
        return "\n\n".join(parts) if parts else "No wiki match."

    # SQL path
    sql_blocks = [b for b in results if b.get("tool") == "sql_query"]
    if sql_blocks:
        data = sql_blocks[0].get("result", [])
        if data and isinstance(data, list) and not data[0].get("error"):
            parts = ["**Top results:**"]
            for row in data[:8]:
                line = " · ".join(
                    f"{k}: {v}" for k, v in row.items() if v is not None
                )
                parts.append(f"- {line}")
            return "\n".join(parts)

    return "No results."
