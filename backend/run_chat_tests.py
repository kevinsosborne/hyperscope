"""End-to-end test of the upgraded AskAtlas chat agent.

Runs the 6 sample queries against answer_question() and writes a
human-readable markdown report to data/cache/chat_test_results.md.

Usage:
    cd backend
    ./.venv/Scripts/python.exe run_chat_tests.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

# Ensure project root is on PYTHONPATH for `pipelines` + `services` imports
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv
load_dotenv()

from pipelines.atlas_chat_tools import answer_question  # noqa: E402


QUESTIONS = [
    "What are the main concerns about data centers in Prince William County?",
    "What did AWS commit to for the PW Digital Gateway site?",
    "What does the Loudoun zoning ordinance say about noise?",
    "What does JLARC 2024 say about data center water use?",
    "What's Virginia's policy on residential rate protection?",
    "Has anyone challenged a data center on environmental grounds?",
]


def fmt_citation(c: dict) -> str:
    doc = c.get("document") or "?"
    page = c.get("page_number")
    kind = c.get("kind", "rag")
    tag = c.get("county_tag") or c.get("doc_tag") or c.get("category") or ""
    preview = (c.get("chunk_preview") or "").strip().replace("\n", " ")[:240]
    bits = [f"`{doc}`"]
    if page:
        bits.append(f"p.{page}")
    bits.append(f"[{kind}]")
    if tag:
        bits.append(f"({tag})")
    speaker = c.get("speaker")
    if speaker:
        bits.append(f"— {speaker}")
    return " ".join(bits) + (f"\n    > {preview}" if preview else "")


async def run_one(idx: int, q: str) -> dict:
    print(f"\n=== Q{idx}: {q}")
    t0 = time.time()
    try:
        out = await answer_question(q)
    except Exception as e:
        print(f"  FAILED: {type(e).__name__}: {e}")
        return {"q": q, "error": str(e)[:400]}
    dt = time.time() - t0
    print(f"  kind={out.get('kind')} county={out.get('county')} "
          f"citations={len(out.get('citations', []))} took={dt:.1f}s")
    out["_elapsed_sec"] = round(dt, 2)
    return out


async def main():
    results = []
    for i, q in enumerate(QUESTIONS, 1):
        r = await run_one(i, q)
        results.append(r)

    # Render markdown report
    out_dir = Path(__file__).resolve().parent / "data" / "cache"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "chat_test_results.md"

    lines: list[str] = []
    lines.append("# AskAtlas Chat — End-to-End Test Results")
    lines.append("")
    lines.append(f"_Generated {time.strftime('%Y-%m-%d %H:%M:%S')}_")
    lines.append("")
    lines.append(
        f"Backend: `pipelines/atlas_chat_tools.answer_question()` · "
        f"Vertex RAG corpus = `{os.getenv('VERTEX_RAG_CORPUS','(env missing)')}`"
    )
    lines.append("")
    lines.append("Tools available to the dispatcher:")
    lines.append("- `classify` — Flash classifier picks question kind + entities")
    lines.append("- `rag_query` — Gemini 2.5 Pro grounded on the Vertex RAG corpus, "
                 "optional county filter (LOUDOUN_ / PWC_), optional rubric inlining")
    lines.append("- `concerns_search` — verbatim SQL pull of BOS / Planning quotes")
    lines.append("- `wiki_search` — Claude-authored facility briefs + operator wikis")
    lines.append("- `sql_query` — guarded SELECTs against the cache DB")
    lines.append("")
    lines.append("---")
    lines.append("")
    for i, r in enumerate(results, 1):
        lines.append(f"## Q{i}. {r.get('q') if 'q' in r else QUESTIONS[i-1]}")
        if r.get("error"):
            lines.append(f"**ERROR:** `{r['error']}`")
            lines.append("")
            continue
        lines.append(
            f"- kind: `{r.get('kind')}` · county: `{r.get('county')}` · "
            f"operator: `{r.get('operator')}` · facility: `{r.get('facility')}`"
        )
        lines.append(f"- tool_plan: `{ ' -> '.join(r.get('tool_plan', [])) }`")
        lines.append(f"- citations: {len(r.get('citations', []))} · "
                     f"elapsed: {r.get('_elapsed_sec','?')} s")
        lines.append("")
        lines.append("**Answer:**")
        lines.append("")
        lines.append(r.get("answer", "(empty)"))
        lines.append("")
        cites = r.get("citations") or []
        if cites:
            lines.append("**Citations:**")
            lines.append("")
            for c in cites[:8]:
                lines.append(f"- {fmt_citation(c)}")
            lines.append("")
        lines.append("---")
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
