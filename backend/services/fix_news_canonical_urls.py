"""One-shot: resolve every Google News redirect URL in rag_news_uploads.json
to its publisher canonical URL using the GNewsDecoder. Updates the ledger in
place so AskAtlas citation lookup serves the real article link, not a
short-lived signed redirect that 404s when the user clicks it.

Run from backend/:
    python -m services.fix_news_canonical_urls
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import httpx

from .rag_news_upload import GNewsDecoder

log = logging.getLogger("fix_news_canonical_urls")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

LEDGER = Path(__file__).resolve().parent.parent / "data" / "rag_news_uploads.json"


def run() -> dict:
    if not LEDGER.exists():
        raise RuntimeError(f"ledger not found: {LEDGER}")
    blob = json.loads(LEDGER.read_text(encoding="utf-8"))
    if isinstance(blob, dict) and "uploads" in blob:
        items = blob["uploads"]
        wrapped = True
    elif isinstance(blob, list):
        items = blob
        wrapped = False
    else:
        raise RuntimeError(f"unexpected ledger shape: {type(blob).__name__}")
    log.info("loaded %d news entries", len(items))
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    stats = {"total": len(items), "decoded": 0, "kept": 0, "failed": 0, "non_gnews": 0}
    with httpx.Client(headers=headers, timeout=30.0, follow_redirects=True) as client:
        dec = GNewsDecoder(client)
        for it in items:
            u = it.get("source_url") or ""
            if not u or "news.google.com" not in u:
                stats["non_gnews"] += 1
                continue
            canonical = dec.decode(u)
            if canonical and "news.google.com" not in canonical:
                # Preserve original under _gnews_redirect for audit, swap source_url
                it["_gnews_redirect"] = u
                it["source_url"] = canonical
                stats["decoded"] += 1
            else:
                stats["failed"] += 1
    out_blob = blob if wrapped else items
    if wrapped:
        blob["uploads"] = items
    LEDGER.write_text(json.dumps(out_blob, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("done: %s", stats)
    return stats


if __name__ == "__main__":
    out = run()
    print(json.dumps(out, indent=2))
