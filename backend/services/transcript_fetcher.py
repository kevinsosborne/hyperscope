"""Fetch real YouTube transcripts for county BOS / Planning Commission meetings.

Uses yt-dlp's subtitle extraction (more robust than youtube-transcript-api which
broke against YouTube's 2024 API changes). Caches full transcript text +
timestamped segments into the `meetings` table for the pipeline to consume.
"""
from __future__ import annotations

import glob
import json
import logging
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass

from .cache import get_conn

log = logging.getLogger("transcript_fetcher")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


# ---------- Curated meeting list ----------
# Real YouTube video IDs verified via search for VA-county data-center public meetings.
DEMO_MEETINGS: list[dict] = [
    # PEC Loudoun community meeting on data centers + energy infrastructure (81 min)
    # Covers concerns about Loudoun data center growth across the cluster.
    {
        "facility_name_substring": "Digital Realty ACC7",
        "title": "Piedmont Environmental Council — Loudoun Data Centers + Energy Infrastructure Community Meeting",
        "date": "2024-03-04",
        "video_id": "2kDRy1VNrNE",
        "relevance_score": 0.85,
        "one_line_summary": "81-min virtual community meeting on Loudoun data center buildout impacts: water, transmission lines, residential proximity.",
    },
    # Loudoun Climate "Belmont Innovation Campus Public Hearing" (183 min)
    # Real BOS public hearing on a major Loudoun DC application.
    {
        "facility_name_substring": "AWS Ashburn AVA12",
        "title": "Loudoun County BOS — Belmont Innovation Campus Public Hearing",
        "date": "2024-03-13",
        "video_id": "9WRu7X5o55Y",
        "relevance_score": 1.0,
        "one_line_summary": "183-min public hearing on Belmont Innovation Campus DC proposal; residents + supervisors debate setbacks, energy use, traffic.",
    },
    # Fairfax County official Data Center Zoning Ordinance Community Meeting (70 min)
    {
        "facility_name_substring": "Equinix DC1 Vienna",
        "title": "Fairfax County — Data Centers Zoning Ordinance Amendment Community Meeting",
        "date": "2024-05-06",
        "video_id": "BWP-PJFGhJU",
        "relevance_score": 0.9,
        "one_line_summary": "Official Fairfax County community meeting on proposed DC zoning amendments; staff + public comment.",
    },
    # PEC Warrenton Town Hall on Amazon Data Center + Dominion Transmission (59 min)
    {
        "facility_name_substring": "Amazon Fauquier",
        "title": "Piedmont Environmental Council — Warrenton Town Hall on Amazon DC + Dominion Transmission",
        "date": "2024-02-15",
        "video_id": "7MxSEemlnrg",
        "relevance_score": 1.0,
        "one_line_summary": "Community town hall on proposed Amazon DC in Fauquier + new Dominion transmission lines through battlefields.",
    },
    # WUSA9 news clip — Loudoun votes down Belmont DC facility
    {
        "facility_name_substring": "Digital Realty ACC11",
        "title": "WUSA9 — Loudoun County votes down proposal to bring new data center facility to Belmont",
        "date": "2024-04-10",
        "video_id": "AFqhzLY6IBc",
        "relevance_score": 0.6,
        "one_line_summary": "Loudoun BOS vote-down news segment; quotes from supervisors + community.",
    },
    # DC News Now — Loudoun restricts data centers in NoVA
    {
        "facility_name_substring": "QTS Ashburn DC1",
        "title": "DC News Now — Loudoun County looks to restrict data centers in Northern Virginia",
        "date": "2024-05-14",
        "video_id": "D18Qo0rhpJ4",
        "relevance_score": 0.7,
        "one_line_summary": "News coverage of Loudoun County BOS new restrictions on DC siting + setback requirements.",
    },
    # Fairfax measure regulates DCs news segment
    {
        "facility_name_substring": "Digital Realty Chantilly",
        "title": "DC News Now — Fairfax County passes measure to regulate where data centers can be built",
        "date": "2024-06-25",
        "video_id": "UHw0aMGCB-0",
        "relevance_score": 0.7,
        "one_line_summary": "News coverage of Fairfax BOS passage of zoning amendment limiting DC siting.",
    },
    # Robert Duvall + Amazon DC opposition (Fauquier)
    {
        "facility_name_substring": "Amazon Fauquier",
        "title": "WUSA9 — Legendary actor Robert Duvall opposes Amazon Data Center in Virginia",
        "date": "2024-03-22",
        "video_id": "VoVen59ho7U",
        "relevance_score": 0.5,
        "one_line_summary": "News segment featuring high-profile opposition + community pushback narratives.",
    },
]


@dataclass
class FetchResult:
    success: bool
    full_text: str = ""
    n_segments: int = 0
    duration_sec: float = 0.0
    error: str | None = None


def _parse_json3_subs(path: str) -> tuple[str, int, float]:
    """Parse yt-dlp's json3 subtitle output → (full_text_with_timestamps, n_events, duration_sec)."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    events = data.get("events", [])
    parts: list[str] = []
    last_marker = -1
    last_end = 0.0
    for ev in events:
        if "segs" not in ev:
            continue
        start_ms = ev.get("tStartMs", 0)
        start = start_ms / 1000.0
        # Insert timestamp markers every 30s so the LLM can recover times
        marker = int(start) // 30
        if marker > last_marker:
            parts.append(f"\n[{int(start) // 60:02d}:{int(start) % 60:02d}] ")
            last_marker = marker
        for seg in ev["segs"]:
            txt = (seg.get("utf8") or "").strip()
            if txt and txt != "\n":
                parts.append(txt)
        dur_ms = ev.get("dDurationMs", 0)
        last_end = (start_ms + dur_ms) / 1000.0
    return " ".join(parts).strip(), len(events), last_end


def fetch_transcript(video_id: str, delay_sec: float = 0.0) -> FetchResult:
    """Try to fetch a YouTube transcript via yt-dlp."""
    if delay_sec > 0:
        time.sleep(delay_sec)
    try:
        import yt_dlp  # type: ignore
    except ImportError as e:
        return FetchResult(False, error=f"yt-dlp not installed: {e}")

    tmpdir = tempfile.mkdtemp(prefix="hyperscope_yt_")
    try:
        opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["en", "en-US", "en-orig"],
            "subtitlesformat": "json3",
            "outtmpl": os.path.join(tmpdir, "%(id)s.%(ext)s"),
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([f"https://www.youtube.com/watch?v={video_id}"])
        files = sorted(glob.glob(os.path.join(tmpdir, f"{video_id}*.json3")))
        if not files:
            return FetchResult(False, error="No subtitle file produced.")
        full_text, n_segments, duration = _parse_json3_subs(files[0])
        return FetchResult(
            success=True,
            full_text=full_text,
            n_segments=n_segments,
            duration_sec=duration,
        )
    except Exception as e:
        return FetchResult(False, error=f"{type(e).__name__}: {str(e)[:200]}")
    finally:
        try:
            shutil.rmtree(tmpdir, ignore_errors=True)
        except Exception:
            pass


def cache_demo_meetings(retry_429_after_sec: int = 60) -> dict[str, int]:
    """Pre-fetch all DEMO_MEETINGS into the meetings table.

    Strategy:
    - Loop the list 1-3 times.
    - On 429, wait `retry_429_after_sec` and try the failed ones again.
    - Records w/ a successfully-fetched transcript are inserted; others get
      metadata-only rows so the demo still has meeting references.
    """
    counts: dict[str, int] = {}
    remaining = list(DEMO_MEETINGS)
    inter_request_delay = 3.0   # be polite

    for pass_n in range(3):
        if not remaining:
            break
        log.info("=== Pass %d (%d meetings) ===", pass_n + 1, len(remaining))
        next_remaining: list[dict] = []
        for m in remaining:
            log.info("Fetching transcript for: %s (%s)", m["title"][:60], m["video_id"])
            result = fetch_transcript(m["video_id"], delay_sec=inter_request_delay)
            if result.success:
                log.info(
                    "  OK %d segs / %d sec / %d chars",
                    result.n_segments, int(result.duration_sec), len(result.full_text),
                )
                _save_meeting(m, transcript_text=result.full_text, available=1)
                counts[m["facility_name_substring"]] = counts.get(m["facility_name_substring"], 0) + 1
            elif "429" in (result.error or ""):
                log.warning("  RATE-LIMITED, will retry next pass: %s", result.error)
                next_remaining.append(m)
            else:
                log.warning("  FAIL %s -- caching metadata only", result.error)
                _save_meeting(m, transcript_text=None, available=0)
        if next_remaining:
            log.info("Pass %d had %d 429s; sleeping %ds before retry...",
                     pass_n + 1, len(next_remaining), retry_429_after_sec)
            time.sleep(retry_429_after_sec)
        remaining = next_remaining

    # Anything still stuck: save metadata only.
    for m in remaining:
        _save_meeting(m, transcript_text=None, available=0)
        log.warning("Gave up on %s -- saved metadata only", m["video_id"])

    return counts


def _save_meeting(m: dict, transcript_text: str | None, available: int) -> None:
    with get_conn() as conn:
        facility = conn.execute(
            "SELECT id FROM facilities WHERE name LIKE ? LIMIT 1",
            (f"%{m['facility_name_substring']}%",),
        ).fetchone()
        if not facility:
            log.warning("  No atlas match for '%s'", m["facility_name_substring"])
            return
        yt_url = f"https://www.youtube.com/watch?v={m['video_id']}"
        # Dedupe: skip if already inserted with same video_id
        existing = conn.execute(
            "SELECT id, transcript_available FROM meetings WHERE youtube_url = ?",
            (yt_url,),
        ).fetchone()
        if existing and (existing["transcript_available"] or transcript_text is None):
            return
        if existing:
            conn.execute(
                """UPDATE meetings SET transcript_text = ?, transcript_available = ?,
                   summary = ? WHERE id = ?""",
                (transcript_text, available, m["one_line_summary"], existing["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO meetings
                    (facility_id, title, meeting_date, youtube_url,
                     transcript_text, transcript_available, relevance_score, summary)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (facility["id"], m["title"], m["date"], yt_url, transcript_text,
                 available, m["relevance_score"], m["one_line_summary"]),
            )


if __name__ == "__main__":
    counts = cache_demo_meetings()
    total = sum(counts.values())
    print(f"\nCached {total} transcripts across {len(counts)} facilities:")
    for k, v in counts.items():
        print(f"  {k:35s} -> {v} transcripts")
