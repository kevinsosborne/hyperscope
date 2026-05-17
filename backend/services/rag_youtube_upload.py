"""Ingest a YouTube video transcript into the Vertex RAG corpus.

Usage:
    python -m services.rag_youtube_upload --video-id fAPusgiz4B8
    python -m services.rag_youtube_upload --url "https://www.youtube.com/watch?v=fAPusgiz4B8"

Fetches metadata via YouTube Data API v3 (title, channel, publish date,
description). Pulls transcript via youtube-transcript-api. Saves the
combined text to backend/data/cache/youtube_rag/{video_id}.txt with a
metadata header, then uploads to the Vertex RAG corpus w/ display_name
prefix YOUTUBE_{video_id}_{slug}.

Tagged metadata so AskAtlas can cite the source URL + speaker timestamps.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("rag_youtube_upload")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_ROOT / "data"
CACHE_DIR = DATA_DIR / "cache" / "youtube_rag"
LEDGER_PATH = DATA_DIR / "rag_youtube_uploads.json"

CORPUS_NAME = os.getenv("VERTEX_RAG_CORPUS", "")
PROJECT_ID = os.getenv("GCP_PROJECT_ID", "")
REGION = os.getenv("GCP_REGION", "us-east5")
YT_KEY = os.getenv("YOUTUBE_DATA_API_KEY", "")


def _slugify(s: str, max_len: int = 60) -> str:
    s = re.sub(r"[^\w\s-]", "", (s or "").lower())
    s = re.sub(r"[\s_-]+", "-", s).strip("-")
    return s[:max_len]


def _fallback_oembed_metadata(video_id: str) -> dict[str, Any]:
    """When YouTube Data API is unavailable (IP-restricted key, etc.) we still
    want at least a title. oEmbed is unauthenticated + browser-friendly."""
    try:
        r = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            timeout=15.0,
            headers={"User-Agent": "Mozilla/5.0 Hyperscope/1.0"},
            follow_redirects=True,
        )
        if r.status_code == 200:
            d = r.json()
            return {
                "title": d.get("title", f"YouTube {video_id}"),
                "channel": d.get("author_name", ""),
                "channel_id": "",
                "published_at": "",
                "description": "",
                "duration": "",
            }
    except Exception as e:
        log.warning("oEmbed fallback failed: %s", e)
    return {
        "title": f"YouTube {video_id}",
        "channel": "", "channel_id": "", "published_at": "",
        "description": "", "duration": "",
    }


def fetch_metadata(video_id: str) -> dict[str, Any]:
    if not YT_KEY:
        log.warning("YOUTUBE_DATA_API_KEY missing; using oEmbed fallback")
        return _fallback_oembed_metadata(video_id)
    url = "https://www.googleapis.com/youtube/v3/videos"
    try:
        r = httpx.get(
            url,
            params={
                "id": video_id,
                "part": "snippet,contentDetails",
                "key": YT_KEY,
            },
            timeout=30.0,
        )
        if r.status_code == 403:
            log.warning("YouTube Data API 403 (likely IP/referrer restriction); falling back to oEmbed")
            return _fallback_oembed_metadata(video_id)
        r.raise_for_status()
        d = r.json()
        items = d.get("items", [])
        if not items:
            log.warning("video %s not found via Data API; falling back to oEmbed", video_id)
            return _fallback_oembed_metadata(video_id)
        sn = items[0].get("snippet", {})
        return {
            "title": sn.get("title", ""),
            "channel": sn.get("channelTitle", ""),
            "channel_id": sn.get("channelId", ""),
            "published_at": sn.get("publishedAt", ""),
            "description": sn.get("description", "")[:2000],
            "duration": items[0].get("contentDetails", {}).get("duration", ""),
        }
    except Exception as e:
        log.warning("Data API call failed (%s); falling back to oEmbed", e)
        return _fallback_oembed_metadata(video_id)


def fetch_transcript(video_id: str) -> tuple[str, list[dict[str, Any]]]:
    """Return (joined_text_w_timestamps, raw_segments)."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        raise RuntimeError("youtube-transcript-api missing; pip install youtube-transcript-api")

    # API differs across versions. Use a defensive path that handles both.
    segs: list[dict[str, Any]] = []
    try:
        # Newer API: instance.fetch(video_id) returns FetchedTranscript
        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id)
        if hasattr(fetched, "to_raw_data"):
            segs = fetched.to_raw_data()
        elif hasattr(fetched, "snippets"):
            segs = [
                {"text": s.text, "start": s.start, "duration": s.duration}
                for s in fetched.snippets
            ]
        else:
            segs = list(fetched)
    except Exception:
        # Older API
        segs = YouTubeTranscriptApi.get_transcript(video_id)  # type: ignore[attr-defined]

    def _fmt_ts(t: float) -> str:
        m, s = divmod(int(t), 60)
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"

    lines = []
    for s in segs:
        ts = _fmt_ts(s.get("start", 0))
        text = (s.get("text") or "").replace("\n", " ").strip()
        if text:
            lines.append(f"[{ts}] {text}")
    return "\n".join(lines), segs


def save_text(video_id: str, meta: dict, transcript: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    title_slug = _slugify(meta.get("title", "untitled"))
    fname = CACHE_DIR / f"{video_id}_{title_slug}.txt"
    header = "\n".join([
        f"# YouTube video transcript",
        f"# Video ID: {video_id}",
        f"# URL: https://www.youtube.com/watch?v={video_id}",
        f"# Title: {meta.get('title')}",
        f"# Channel: {meta.get('channel')}",
        f"# Published: {meta.get('published_at')}",
        f"# Duration: {meta.get('duration')}",
        f"",
        f"## Description",
        meta.get("description", "") or "",
        f"",
        f"## Transcript (timestamped)",
        f"",
    ])
    fname.write_text(header + transcript, encoding="utf-8")
    log.info("wrote transcript: %s (%d bytes)", fname, fname.stat().st_size)
    return fname


def upload_to_rag(file_path: Path, video_id: str, meta: dict, force: bool = False) -> dict:
    import vertexai
    from vertexai import rag

    vertexai.init(project=PROJECT_ID, location=REGION)

    title_slug = _slugify(meta.get("title", "untitled"))
    display_name = f"YOUTUBE_{video_id}_{title_slug}"

    # Dedupe: if already in corpus, return existing OR delete + re-upload if --force
    existing = []
    try:
        existing = [f for f in rag.list_files(CORPUS_NAME) if f.display_name == display_name]
    except Exception as e:
        log.warning("list_files failed (continuing anyway): %s", e)
    if existing and not force:
        log.info("display_name already in corpus: %s", display_name)
        return {
            "display_name": display_name,
            "rag_file_name": existing[0].name,
            "status": "already_present",
            "source_url": f"https://www.youtube.com/watch?v={video_id}",
        }
    if existing and force:
        for f in existing:
            try:
                rag.delete_file(f.name)
                log.info("deleted existing rag file: %s", f.name)
            except Exception as e:
                log.warning("delete failed: %s", e)

    desc = (
        f"YouTube transcript — {meta.get('title')} ({meta.get('channel')}, "
        f"{meta.get('published_at','')[:10]}). "
        f"Source URL: https://www.youtube.com/watch?v={video_id}"
    )
    res = rag.upload_file(
        corpus_name=CORPUS_NAME,
        path=str(file_path),
        display_name=display_name,
        description=desc,
    )
    log.info("uploaded to RAG: %s", res.name)
    return {
        "display_name": display_name,
        "rag_file_name": res.name,
        "status": "uploaded",
        "source_url": f"https://www.youtube.com/watch?v={video_id}",
        "title": meta.get("title"),
        "channel": meta.get("channel"),
        "published_at": meta.get("published_at"),
    }


def update_ledger(record: dict) -> None:
    items = []
    if LEDGER_PATH.exists():
        try:
            items = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        except Exception:
            items = []
    # Dedupe by display_name
    items = [i for i in items if i.get("display_name") != record.get("display_name")]
    items.append(record)
    LEDGER_PATH.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("ledger updated: %s (%d total)", LEDGER_PATH, len(items))


def _video_id_from_url(url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|/watch\?v=)([A-Za-z0-9_-]{11})", url)
    if m:
        return m.group(1)
    if re.match(r"^[A-Za-z0-9_-]{11}$", url):
        return url
    raise ValueError(f"can't parse video id from: {url}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video-id", help="YouTube video ID (11 chars)")
    ap.add_argument("--url", help="Full YouTube URL")
    ap.add_argument("--force", action="store_true", help="Delete existing + re-upload")
    args = ap.parse_args(argv)

    vid = args.video_id or (_video_id_from_url(args.url) if args.url else None)
    if not vid:
        ap.error("provide --video-id or --url")

    log.info("ingesting video %s", vid)
    meta = fetch_metadata(vid)
    log.info("meta: %s — %s", meta["channel"], meta["title"])

    transcript, segs = fetch_transcript(vid)
    log.info("transcript: %d segments, %d chars", len(segs), len(transcript))

    fpath = save_text(vid, meta, transcript)
    record = upload_to_rag(fpath, vid, meta, force=args.force)
    update_ledger(record)
    print(json.dumps(record, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
