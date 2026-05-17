"""Smoke-test the NEWS_-augmented RAG corpus with 3 citizen-style queries.

Runs each query through pipelines.atlas_chat_tools.answer_question() and writes
a markdown report to backend/data/cache/news_rag/smoke_test.md (path required
by the spec).

Usage:
    cd backend
    .venv/Scripts/python.exe -m scripts.smoke_test_news_rag
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

# Project root on sys.path so `pipelines` + `services` resolve when called
# from anywhere.
BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402
load_dotenv(BACKEND / ".env")

from pipelines.atlas_chat_tools import answer_question  # noqa: E402


QUESTIONS = [
    "What's the latest reporting on PW Digital Gateway?",
    "What does Virginia Mercury say about Dominion rate cases?",
    "Has anyone written about water use at AWS data centers in Virginia?",
]


def fmt_citation(c: dict) -> str:
    doc = c.get("document") or "?"
    page = c.get("page_number")
    kind = c.get("kind", "rag")
    tag = (c.get("doc_tag") or c.get("county_tag")
           or c.get("category") or "")
    preview = (c.get("chunk_preview") or "").strip()
    preview = preview.replace("\n", " ")[:240]
    bits = [f"`{doc}`"]
    if page:
        bits.append(f"p.{page}")
    bits.append(f"[{kind}]")
    if tag:
        bits.append(f"({tag})")
    return " ".join(bits) + (f"\n    > {preview}" if preview else "")


async def run_one(idx: int, q: str) -> dict:
    print(f"\n=== Q{idx}: {q}")
    t0 = time.time()
    try:
        out = await answer_question(q)
    except Exception as e:
        print(f"  FAILED: {type(e).__name__}: {e}")
        return {"q": q, "error": str(e)[:500]}
    dt = time.time() - t0
    n_cites = len(out.get("citations") or [])
    n_news = sum(
        1 for c in (out.get("citations") or [])
        if isinstance(c.get("document"), str)
        and c["document"].startswith("NEWS_")
    )
    print(
        f"  kind={out.get('kind')} county={out.get('county')} "
        f"citations={n_cites} NEWS_cites={n_news} took={dt:.1f}s"
    )
    out["_elapsed_sec"] = round(dt, 2)
    out["q"] = q
    return out


async def main():
    results = []
    for i, q in enumerate(QUESTIONS, 1):
        results.append(await run_one(i, q))

    out_dir = BACKEND / "data" / "cache" / "news_rag"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "smoke_test.md"

    lines: list[str] = []
    lines.append("# AskAtlas NEWS_ RAG Smoke Test")
    lines.append("")
    lines.append(f"_Generated {time.strftime('%Y-%m-%d %H:%M:%S')} UTC_")
    lines.append("")
    lines.append(
        f"Backend: `pipelines/atlas_chat_tools.answer_question()` · "
        f"Vertex RAG corpus = `{os.getenv('VERTEX_RAG_CORPUS','(env missing)')}`"
    )
    lines.append("")
    lines.append(
        "Purpose: confirm that the NEWS_-prefixed news article documents "
        "ingested by `services.rag_news_upload` are retrievable + cited by "
        "the chat agent for citizen-style questions about recent reporting."
    )
    lines.append("")
    lines.append("---")
    lines.append("")
    for i, r in enumerate(results, 1):
        lines.append(f"## Q{i}. {r.get('q')}")
        lines.append("")
        if r.get("error"):
            lines.append(f"**ERROR:** `{r['error']}`")
            lines.append("")
            continue
        cites = r.get("citations") or []
        n_news = sum(
            1 for c in cites
            if isinstance(c.get("document"), str)
            and c["document"].startswith("NEWS_")
        )
        lines.append(
            f"- kind: `{r.get('kind')}` · county: `{r.get('county')}` · "
            f"tool_plan: `{ ' -> '.join(r.get('tool_plan', [])) }`"
        )
        lines.append(
            f"- citations: {len(cites)} (of which NEWS_: {n_news}) · "
            f"elapsed: {r.get('_elapsed_sec','?')} s"
        )
        lines.append("")
        lines.append("**Answer:**")
        lines.append("")
        lines.append(r.get("answer", "(empty)"))
        lines.append("")
        if cites:
            lines.append("**Citations:**")
            lines.append("")
            for c in cites[:10]:
                lines.append(f"- {fmt_citation(c)}")
            lines.append("")
        lines.append("---")
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
