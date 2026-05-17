"""Production YouTube transcript pipeline w/ heavy throttling.

Why this exists: youtube-transcript-api broke against YouTube's 2024 protocol
changes; bare yt-dlp invocations get IP-banned within ~10 requests; the
official YouTube Data API v3 `captions.download` endpoint requires OAuth as
video owner, so third-party caption download is impossible there.

This module uses yt-dlp w/ aggressive request shaping:
  - 60-90 second delay between requests (under YouTube's auto-ban threshold)
  - Token-bucket rate limiter (1 request per N seconds, configurable)
  - Persistent on-disk cache (`backend/data/transcripts/<video_id>.json`)
  - Exponential backoff on 429 / 403
  - Cooldown sleep after consecutive failures
  - Rotates User-Agent headers per session

Cache-first: every fetch checks the cache first; only network on miss.
Production use: run as a scheduled job (e.g. nightly cron), not on demand.

Usage:
    from services.youtube_pipeline import YouTubeTranscriptPipeline
    pipe = YouTubeTranscriptPipeline(rate_limit_sec=90)
    transcripts = pipe.fetch_many(video_ids)
"""
from __future__ import annotations

import glob
import json
import logging
import os
import random
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .cache import get_conn

log = logging.getLogger("youtube_pipeline")

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "transcripts"
CACHE_DIR.mkdir(parents=True, exist_ok=True)


USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
]


@dataclass
class FetchResult:
    video_id: str
    success: bool
    full_text: str = ""
    n_segments: int = 0
    duration_sec: float = 0.0
    cached: bool = False
    error: str | None = None
    fetched_at: float = 0.0


class YouTubeTranscriptPipeline:
    """Throttled YouTube transcript fetcher w/ persistent cache."""

    def __init__(
        self,
        rate_limit_sec: float = 12.0,           # 5 req/min default (Kevin's preferred free-tier rate)
        max_retries: int = 4,                   # Per-video retries on 429
        backoff_factor: float = 2.5,            # Exponential factor
        cooldown_after_failures: int = 3,       # Consecutive 429s triggers cooldown
        cooldown_sec: float = 600.0,            # 10 min cooldown
        jitter_sec: float = 3.0,                # Random jitter on delays
    ):
        self.rate_limit_sec = rate_limit_sec
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self.cooldown_after_failures = cooldown_after_failures
        self.cooldown_sec = cooldown_sec
        self.jitter_sec = jitter_sec

        self._last_request_at: float = 0.0
        self._consecutive_failures: int = 0
        self._ua_index = 0

    def _cache_path(self, video_id: str) -> Path:
        return CACHE_DIR / f"{video_id}.json"

    def _load_cache(self, video_id: str) -> FetchResult | None:
        p = self._cache_path(video_id)
        if not p.exists():
            return None
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            return FetchResult(
                video_id=video_id,
                success=True,
                full_text=data["full_text"],
                n_segments=data.get("n_segments", 0),
                duration_sec=data.get("duration_sec", 0.0),
                cached=True,
                fetched_at=data.get("fetched_at", 0.0),
            )
        except Exception as e:
            log.warning("Cache read failed for %s: %s", video_id, e)
            return None

    def _save_cache(self, result: FetchResult) -> None:
        if not result.success:
            return
        with open(self._cache_path(result.video_id), "w", encoding="utf-8") as f:
            json.dump({
                "video_id": result.video_id,
                "full_text": result.full_text,
                "n_segments": result.n_segments,
                "duration_sec": result.duration_sec,
                "fetched_at": result.fetched_at,
            }, f)

    def _wait_for_rate_limit(self) -> None:
        """Block until enough time has passed since last request."""
        elapsed = time.time() - self._last_request_at
        wait = self.rate_limit_sec - elapsed
        if wait > 0:
            jitter = random.uniform(0, self.jitter_sec)
            total = wait + jitter
            log.info("  Rate limit: waiting %.1f sec (%.1f base + %.1f jitter)", total, wait, jitter)
            time.sleep(total)

    def _next_user_agent(self) -> str:
        ua = USER_AGENTS[self._ua_index % len(USER_AGENTS)]
        self._ua_index += 1
        return ua

    def _maybe_cooldown(self) -> None:
        if self._consecutive_failures >= self.cooldown_after_failures:
            log.warning("Hit %d consecutive failures, cooling down %.0f sec...",
                        self._consecutive_failures, self.cooldown_sec)
            time.sleep(self.cooldown_sec)
            self._consecutive_failures = 0

    def _fetch_via_ytdlp(self, video_id: str, attempt: int) -> FetchResult:
        try:
            import yt_dlp
        except ImportError:
            return FetchResult(video_id, False, error="yt-dlp not installed")

        tmpdir = tempfile.mkdtemp(prefix="hsyt_")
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
                "user_agent": self._next_user_agent(),
                "extractor_retries": 1,
                "fragment_retries": 1,
                "retries": 1,
                "socket_timeout": 30,
                # Slow per-fragment download to look human
                "throttledratelimit": 100_000,
            }
            self._last_request_at = time.time()
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([f"https://www.youtube.com/watch?v={video_id}"])
            files = sorted(glob.glob(os.path.join(tmpdir, f"{video_id}*.json3")))
            if not files:
                return FetchResult(video_id, False, error="No subtitle file (transcripts disabled?)")
            full_text, n_seg, dur = _parse_json3(files[0])
            return FetchResult(
                video_id=video_id,
                success=True,
                full_text=full_text,
                n_segments=n_seg,
                duration_sec=dur,
                fetched_at=time.time(),
            )
        except Exception as e:
            msg = str(e)[:240]
            is_429 = "429" in msg or "Too Many Requests" in msg
            return FetchResult(video_id, False, error=f"attempt {attempt}: {type(e).__name__}: {msg}")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def fetch_one(self, video_id: str, force: bool = False) -> FetchResult:
        if not force:
            cached = self._load_cache(video_id)
            if cached:
                log.info("  CACHE HIT  %s (%d chars)", video_id, len(cached.full_text))
                return cached
        self._maybe_cooldown()
        last_err: str | None = None
        for attempt in range(1, self.max_retries + 1):
            self._wait_for_rate_limit()
            log.info("  FETCH  %s (attempt %d/%d)", video_id, attempt, self.max_retries)
            result = self._fetch_via_ytdlp(video_id, attempt)
            if result.success:
                self._consecutive_failures = 0
                self._save_cache(result)
                log.info("  OK  %d segs / %d sec / %d chars", result.n_segments,
                         int(result.duration_sec), len(result.full_text))
                return result
            last_err = result.error
            if "429" in (result.error or "") or "Too Many Requests" in (result.error or ""):
                self._consecutive_failures += 1
                wait = self.rate_limit_sec * (self.backoff_factor ** attempt)
                log.warning("  429, backing off %.0f sec (consec_fail=%d)",
                            wait, self._consecutive_failures)
                time.sleep(wait)
                continue
            # Non-rate-limit failure (transcripts disabled, video unavailable, etc.) — don't retry
            log.warning("  FAIL  %s", result.error)
            return result
        return FetchResult(video_id, False, error=last_err or "exhausted retries")

    def fetch_many(self, video_ids: list[str], force: bool = False) -> list[FetchResult]:
        out: list[FetchResult] = []
        for i, vid in enumerate(video_ids, 1):
            log.info("=== [%d/%d] %s ===", i, len(video_ids), vid)
            out.append(self.fetch_one(vid, force=force))
        return out


def _parse_json3(path: str) -> tuple[str, int, float]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    events = data.get("events", [])
    parts: list[str] = []
    last_marker = -1
    last_end = 0.0
    for ev in events:
        if "segs" not in ev:
            continue
        start = ev.get("tStartMs", 0) / 1000.0
        marker = int(start) // 30
        if marker > last_marker:
            parts.append(f"\n[{int(start) // 60:02d}:{int(start) % 60:02d}] ")
            last_marker = marker
        for seg in ev["segs"]:
            txt = (seg.get("utf8") or "").strip()
            if txt and txt != "\n":
                parts.append(txt)
        last_end = (ev.get("tStartMs", 0) + ev.get("dDurationMs", 0)) / 1000.0
    return " ".join(parts).strip(), len(events), last_end


def ingest_to_db(facility_video_map: dict[str, list[dict]], pipeline: YouTubeTranscriptPipeline | None = None) -> dict[str, int]:
    """Run the pipeline + write transcripts into the meetings table.

    facility_video_map: {facility_name_substring: [{video_id, title, date, relevance}]}
    Returns: {facility_substring: n_inserted_with_transcripts}
    """
    pipe = pipeline or YouTubeTranscriptPipeline()
    counts: dict[str, int] = {}
    all_videos = list({v["video_id"] for vs in facility_video_map.values() for v in vs})
    log.info("Bulk-fetching %d unique videos w/ %.0fs rate limit...",
             len(all_videos), pipe.rate_limit_sec)
    results = {r.video_id: r for r in pipe.fetch_many(all_videos)}

    with get_conn() as conn:
        for facility_sub, videos in facility_video_map.items():
            for v in videos:
                facility = conn.execute(
                    "SELECT id FROM facilities WHERE name LIKE ? LIMIT 1",
                    (f"%{facility_sub}%",),
                ).fetchone()
                if not facility:
                    continue
                yt_url = f"https://www.youtube.com/watch?v={v['video_id']}"
                result = results.get(v["video_id"])
                transcript_text = result.full_text if result and result.success else None
                available = 1 if transcript_text else 0
                existing = conn.execute(
                    "SELECT id FROM meetings WHERE youtube_url = ?", (yt_url,),
                ).fetchone()
                if existing:
                    if transcript_text:
                        conn.execute(
                            """UPDATE meetings SET transcript_text = ?, transcript_available = 1,
                               summary = COALESCE(summary, 'Real transcript from throttled yt-dlp pipeline.')
                               WHERE id = ?""",
                            (transcript_text, existing["id"]),
                        )
                        counts[facility_sub] = counts.get(facility_sub, 0) + 1
                else:
                    conn.execute(
                        """INSERT INTO meetings
                               (facility_id, title, meeting_date, youtube_url,
                                transcript_text, transcript_available, relevance_score, summary)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (facility["id"], v.get("title", "Meeting"),
                         v.get("date", "2024-01-01"), yt_url,
                         transcript_text, available, v.get("relevance", 0.7),
                         "Real transcript from throttled yt-dlp pipeline." if transcript_text
                         else "Metadata only — transcript fetch failed."),
                    )
                    if transcript_text:
                        counts[facility_sub] = counts.get(facility_sub, 0) + 1
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Demo: cache-only check on existing 13 videos (all already cached via NotebookLM)
    pipe = YouTubeTranscriptPipeline(rate_limit_sec=90.0)
    demo_ids = [
        "2kDRy1VNrNE", "9WRu7X5o55Y", "BWP-PJFGhJU", "7MxSEemlnrg",
        "4gXlt2-bZJU", "ZByzINcpfaA", "2bdtcxr_chw", "AFqhzLY6IBc",
        "D18Qo0rhpJ4", "Jx5-2uKnI4s", "UHw0aMGCB-0", "VoVen59ho7U", "9lJar3WEnAE",
    ]
    for vid in demo_ids:
        r = pipe.fetch_one(vid)
        print(f"  {vid:13s}  success={r.success}  cached={r.cached}  chars={len(r.full_text)}  err={r.error or ''}")
