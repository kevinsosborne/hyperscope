"""Smoke-test the 3 prompt-level VA_POLICY_ grounding queries end-to-end.

Run after the rag_va_policy_upload pipeline completes. Saves results +
citations to data/cache/va_policy_rag/smoke_test.md.

Usage:
    cd backend
    ./.venv/Scripts/python.exe scripts/smoke_test_va_policy.py
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from pipelines.atlas_chat_tools import answer_question  # noqa: E402


QUESTIONS = [
    "What does Virginia's GS-5 rate class do?",
    "How much will my electric bill go up from data centers?",
    "What is PJM's capacity auction telling us about Virginia?",
]


def fmt_citation(c: dict) -> str:
    doc = c.get("document") or "?"
    page = c.get("page_number")
    kind = c.get("kind", "rag")
    tag = c.get("county_tag") or c.get("doc_tag") or ""
    preview = (c.get("chunk_preview") or "").strip().replace("\n", " ")[:280]
    bits = [f"`{doc}`"]
    if page:
        bits.append(f"p.{page}")
    bits.append(f"[{kind}]")
    if tag:
        bits.append(f"({tag})")
    line = " ".join(bits)
    return line + (f"\n    > {preview}" if preview else "")


async def run_one(idx: int, q: str) -> dict:
    print(f"\n=== Q{idx}: {q}")
    t0 = time.time()
    try:
        out = await answer_question(q)
    except Exception as e:
        print(f"  FAILED: {type(e).__name__}: {e}")
        return {"q": q, "error": str(e)[:400]}
    dt = time.time() - t0
    cites = out.get("citations", [])
    print(f"  kind={out.get('kind')} county={out.get('county')} "
          f"citations={len(cites)} took={dt:.1f}s")
    va_hits = [c for c in cites
               if (c.get("document") or "").startswith("VA_POLICY_")
               or (c.get("doc_tag") == "VA State Policy")
               or (c.get("doc_tag") == "JLARC 2024")]
    print(f"  VA_POLICY/JLARC citations: {len(va_hits)}/{len(cites)}")
    out["_elapsed_sec"] = round(dt, 2)
    return out


async def main():
    results = []
    for i, q in enumerate(QUESTIONS, 1):
        r = await run_one(i, q)
        results.append(r)

    out_dir = Path(__file__).resolve().parent.parent / "data" / "cache" / "va_policy_rag"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "smoke_test.md"

    lines = [
        "# VA_POLICY_ Smoke Test",
        "",
        f"Run at: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "Tests 3 questions where the Vertex RAG corpus should now ground "
        "the answer in VA_POLICY_-prefixed documents (SCC fact sheet, "
        "JLARC 2024, PJM auction report, etc.).",
        "",
    ]
    for i, r in enumerate(results, 1):
        lines.append(f"## Q{i}: {r.get('q') or r.get('question', '?')}")
        lines.append("")
        lines.append(f"- kind: `{r.get('kind')}`")
        lines.append(f"- elapsed: {r.get('_elapsed_sec')}s")
        cites = r.get("citations", []) or []
        va_hits = [c for c in cites
                   if (c.get("document") or "").startswith("VA_POLICY_")
                   or (c.get("doc_tag") in ("VA State Policy", "JLARC 2024"))]
        lines.append(f"- citations: {len(cites)} total / "
                     f"{len(va_hits)} VA_POLICY+JLARC")
        lines.append("")
        ans = (r.get("answer") or "").strip()
        if r.get("error"):
            lines.append(f"**ERROR:** `{r['error']}`")
        else:
            lines.append("### Answer")
            lines.append("")
            lines.append(ans or "_(empty)_")
        lines.append("")
        if cites:
            lines.append("### Citations")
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
