"""Daemon: pulls transcripts from queue @ 5 req/min (12s spacing) forever.

Usage (run in a separate terminal):
    cd backend
    .venv/Scripts/activate
    python -m services.background_fetcher

Optional:
    --rate=12          # seconds between requests (default 12 = 5/min)
    --max-fetches=0    # 0 = forever; positive = stop after N successes
    --discover-every=60  # minutes between discovery rounds (default 60)

Stops cleanly on Ctrl+C.
"""
from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

from .cache import get_conn
from .youtube_discovery import discover_round, ensure_schema
from .youtube_pipeline import YouTubeTranscriptPipeline

log = logging.getLogger("daemon")

# Sentinel for clean shutdown
SHUTDOWN = False


def _handle_signal(signum, frame):
    global SHUTDOWN
    log.warning("Caught signal %d, shutting down after current fetch...", signum)
    SHUTDOWN = True


def pop_next_pending() -> dict | None:
    with get_conn() as conn:
        # Prefer longest videos first (most signal per fetch)
        row = conn.execute(
            """SELECT video_id, title, channel_title, duration_sec, matched_query, matched_county
               FROM discovered_videos
               WHERE status = 'pending'
               ORDER BY duration_sec DESC NULLS LAST
               LIMIT 1"""
        ).fetchone()
        return dict(row) if row else None


def mark_fetched(video_id: str, success: bool, error: str | None = None) -> None:
    with get_conn() as conn:
        conn.execute(
            """UPDATE discovered_videos
               SET status = ?, fetched_at = CURRENT_TIMESTAMP
               WHERE video_id = ?""",
            ("fetched" if success else "failed", video_id),
        )


def attach_to_facility(video_id: str, title: str, channel: str,
                       transcript_text: str, county_hint: str | None) -> bool:
    """Heuristic: map a discovered video to the most relevant atlas facility.

    Strategy:
    1. If transcript_text mentions a known operator + county pair → that facility
    2. Else if title/channel mentions a county → most prominent (highest MW) facility in that county
    3. Else skip
    """
    text = f"{title}\n{channel}\n{transcript_text[:5000]}".lower()
    candidates: list[tuple[int, int]] = []  # (score, facility_id)
    with get_conn() as conn:
        facilities = conn.execute(
            """SELECT f.id, f.name, f.county, f.mw_est, o.name op_name
               FROM facilities f JOIN operators o ON o.id = f.operator_id"""
        ).fetchall()
        for f in facilities:
            score = 0
            if f["op_name"].lower() in text:
                score += 3
            if f["county"].lower() in text:
                score += 2
            if f["name"].lower() in text:
                score += 5
            if county_hint and f["county"].lower() == county_hint.lower():
                score += 1
            if score > 0:
                candidates.append((score, f["id"], f["mw_est"] or 0))
        if not candidates:
            return False
        # Prefer highest score; tiebreak by MW
        candidates.sort(key=lambda r: (r[0], r[2]), reverse=True)
        best_facility_id = candidates[0][1]
        yt_url = f"https://www.youtube.com/watch?v={video_id}"
        existing = conn.execute(
            "SELECT id FROM meetings WHERE youtube_url = ?", (yt_url,),
        ).fetchone()
        if existing:
            conn.execute(
                """UPDATE meetings SET transcript_text = ?, transcript_available = 1
                   WHERE id = ?""",
                (transcript_text, existing["id"]),
            )
        else:
            conn.execute(
                """INSERT INTO meetings
                       (facility_id, title, meeting_date, youtube_url,
                        transcript_text, transcript_available, relevance_score, summary)
                   VALUES (?, ?, '2024-01-01', ?, ?, 1, 0.6, 'Auto-discovered + transcribed via background daemon.')""",
                (best_facility_id, title, yt_url, transcript_text),
            )
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rate", type=float, default=12.0, help="Seconds between requests (default 12 = 5/min)")
    ap.add_argument("--max-fetches", type=int, default=0, help="Stop after N successful fetches (0=forever)")
    ap.add_argument("--discover-every", type=int, default=1440, help="Minutes between discovery rounds (default 1440 = 1/day, stays under 10k YouTube Data API free-tier quota)")
    ap.add_argument("--no-discovery", action="store_true", help="Skip discovery, just drain queue")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    ensure_schema()
    pipe = YouTubeTranscriptPipeline(rate_limit_sec=args.rate)
    log.info("Daemon starting. rate=%.1fs/req, discover_every=%dmin", args.rate, args.discover_every)

    n_fetched = 0
    n_failed = 0
    last_discovery = 0.0

    while not SHUTDOWN:
        # Periodic discovery
        if not args.no_discovery and (time.time() - last_discovery) >= args.discover_every * 60:
            try:
                log.info("=== Running discovery round ===")
                stats = discover_round()
                log.info("Discovery: %s", stats)
            except Exception as e:
                log.warning("Discovery failed: %s", e)
            last_discovery = time.time()

        # Pop next pending video
        nxt = pop_next_pending()
        if not nxt:
            log.info("Queue empty. Sleeping 5 min before next check...")
            for _ in range(60):
                if SHUTDOWN:
                    break
                time.sleep(5)
            continue

        vid = nxt["video_id"]
        log.info("Fetching: %s [%s] %s",
                 vid, nxt.get("channel_title", "?"), (nxt.get("title") or "")[:70])
        result = pipe.fetch_one(vid)

        if result.success:
            attached = attach_to_facility(
                video_id=vid,
                title=nxt.get("title") or "Meeting",
                channel=nxt.get("channel_title") or "",
                transcript_text=result.full_text,
                county_hint=nxt.get("matched_county"),
            )
            mark_fetched(vid, success=True)
            n_fetched += 1
            log.info("  OK [%d chars] attached=%s  total=%d", len(result.full_text), attached, n_fetched)
        else:
            mark_fetched(vid, success=False, error=result.error)
            n_failed += 1
            log.warning("  FAIL %s", result.error)

        if args.max_fetches and n_fetched >= args.max_fetches:
            log.info("Max fetches reached (%d). Stopping.", args.max_fetches)
            break

    log.info("Daemon stopped. fetched=%d failed=%d", n_fetched, n_failed)


if __name__ == "__main__":
    main()
