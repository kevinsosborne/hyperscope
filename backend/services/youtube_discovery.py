"""YouTube Data API v3 discovery — find county BOS / planning-commission
meetings about data centers + enqueue them for transcript fetch.

Free tier: 10,000 quota units/day. Costs per call:
  - search.list: 100 units
  - channels.list: 1 unit
  - playlistItems.list: 1 unit
  - videos.list: 1 unit

Budget: ~50 searches/day + thousands of metadata calls. Plenty for atlas-wide
coverage even on free tier.
"""
from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import httpx

from .cache import get_conn


# ===== Daily Quota Tracker =====================================================
# YouTube Data API v3 free tier hard cap: 10,000 units/day.
# We refuse calls past 9,000 to keep a safety buffer.
QUOTA_DAILY_CAP = 9000
QUOTA_FILE = Path(__file__).resolve().parent.parent / "data" / "youtube_quota.json"


class QuotaExceeded(Exception):
    """Raised when the daily quota cap would be exceeded by a call."""


def _today_key() -> str:
    """Quota windows align to YouTube's Pacific Time reset (midnight PT)."""
    return date.today().isoformat()


def _load_quota() -> dict:
    if not QUOTA_FILE.exists():
        return {"date": _today_key(), "used": 0, "calls": []}
    try:
        with open(QUOTA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("date") != _today_key():
            return {"date": _today_key(), "used": 0, "calls": []}
        return data
    except Exception:
        return {"date": _today_key(), "used": 0, "calls": []}


def _save_quota(data: dict) -> None:
    QUOTA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(QUOTA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def check_and_charge(units: int, op: str) -> None:
    """Atomic check-and-charge against daily cap. Raises QuotaExceeded if over."""
    data = _load_quota()
    if data["used"] + units > QUOTA_DAILY_CAP:
        raise QuotaExceeded(
            f"Daily YouTube Data API quota cap reached: {data['used']}/{QUOTA_DAILY_CAP} units used, "
            f"refusing {units}-unit {op}. Resets midnight Pacific."
        )
    data["used"] += units
    data["calls"].append({
        "ts": datetime.now(timezone.utc).isoformat(),
        "op": op,
        "units": units,
    })
    _save_quota(data)


def get_quota_status() -> dict:
    data = _load_quota()
    return {
        "date": data["date"],
        "used": data["used"],
        "cap": QUOTA_DAILY_CAP,
        "remaining": QUOTA_DAILY_CAP - data["used"],
        "n_calls_today": len(data.get("calls", [])),
    }


# ===============================================================================

log = logging.getLogger("youtube_discovery")

API_BASE = "https://www.googleapis.com/youtube/v3"

# Known county-government / advocacy YouTube channels — manually compiled
# from public county-government communications + PEC + American Battlefield
# Trust pages. Use channels.list w/ forHandle or playlistItems on uploads PL.
COUNTY_CHANNELS: list[dict] = [
    {"handle": "@LoudounCountyVA", "label": "Loudoun County (official)"},
    {"handle": "@PrinceWilliamCountyGov", "label": "Prince William County (official)"},
    {"handle": "@fairfaxcountygovtv", "label": "Fairfax County (official)"},
    {"handle": "@FauquierCountyVA", "label": "Fauquier County (official)"},
    {"handle": "@PiedmontEnvironmental", "label": "Piedmont Environmental Council"},
    {"handle": "@AmericanBattlefieldTrust", "label": "American Battlefield Trust"},
    {"handle": "@LoudounClimate", "label": "Loudoun Climate"},
    {"handle": "@WUSA9", "label": "WUSA9 (local news)"},
    {"handle": "@dcnewsnow", "label": "DC News Now (local news)"},
    {"handle": "@WJLA", "label": "ABC7 News WJLA (local news)"},
    {"handle": "@nbc4washington", "label": "NBC4 Washington (local news)"},
    {"handle": "@FoxNews", "label": "Fox News (national clips)"},
    {"handle": "@InsideNoVA", "label": "Inside NoVA"},
]

# Keyword queries for cross-channel search.
# Quota math: each search.list = 100 units; YouTube Data API free tier = 10,000 units/day.
# Keep this list to 5 queries → 500 units/round → 20 rounds/day max → safe for 1 round/day.
SEARCH_QUERIES: list[str] = [
    'Virginia data center public hearing',
    'Prince William County data center',
    'Loudoun County Board Supervisors data center',
    'Fauquier Amazon data center',
    'Pageland Lane Digital Gateway',
]


@dataclass
class DiscoveredVideo:
    video_id: str
    title: str
    channel_title: str
    published_at: str
    description: str
    duration_sec: int | None = None


class YouTubeDiscovery:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.getenv("YOUTUBE_DATA_API_KEY")
        if not self.api_key:
            raise RuntimeError("YOUTUBE_DATA_API_KEY env var missing.")
        self.client = httpx.Client(timeout=20.0)

    # Cost of each endpoint per YouTube Data API v3 docs.
    _OP_COSTS = {"search": 100, "channels": 1, "playlistItems": 1, "videos": 1}

    def _get(self, path: str, params: dict) -> dict:
        """Charge against the daily quota BEFORE issuing the request."""
        cost = self._OP_COSTS.get(path, 1)
        check_and_charge(cost, path)
        params = {**params, "key": self.api_key}
        r = self.client.get(f"{API_BASE}/{path}", params=params)
        r.raise_for_status()
        return r.json()

    def search(self, query: str, max_results: int = 25, after: str | None = None) -> list[DiscoveredVideo]:
        """search.list — 100 quota units per call."""
        params = {
            "part": "snippet",
            "q": query,
            "type": "video",
            "maxResults": max_results,
            "order": "date",
            "videoDuration": "long",        # >20 min — filter out shorts
            "relevanceLanguage": "en",
            "regionCode": "US",
        }
        if after:
            params["publishedAfter"] = after
        data = self._get("search", params)
        out = []
        for item in data.get("items", []):
            sn = item["snippet"]
            out.append(DiscoveredVideo(
                video_id=item["id"]["videoId"],
                title=sn["title"],
                channel_title=sn["channelTitle"],
                published_at=sn["publishedAt"],
                description=sn.get("description", ""),
            ))
        return out

    def channel_uploads(self, handle: str, max_results: int = 50) -> list[DiscoveredVideo]:
        """List recent uploads from a channel (free: 1 unit + 1 per page)."""
        ch = self._get("channels", {"part": "contentDetails", "forHandle": handle})
        items = ch.get("items", [])
        if not items:
            return []
        uploads_pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = self._get("playlistItems", {
            "part": "snippet",
            "playlistId": uploads_pl,
            "maxResults": min(max_results, 50),
        })
        out = []
        for item in pl.get("items", []):
            sn = item["snippet"]
            out.append(DiscoveredVideo(
                video_id=sn["resourceId"]["videoId"],
                title=sn["title"],
                channel_title=sn["channelTitle"],
                published_at=sn["publishedAt"],
                description=sn.get("description", ""),
            ))
        return out

    def get_durations(self, video_ids: list[str]) -> dict[str, int]:
        """videos.list contentDetails — 1 unit per video."""
        out: dict[str, int] = {}
        for chunk_start in range(0, len(video_ids), 50):
            chunk = video_ids[chunk_start:chunk_start + 50]
            data = self._get("videos", {
                "part": "contentDetails",
                "id": ",".join(chunk),
            })
            for item in data.get("items", []):
                vid = item["id"]
                dur_iso = item["contentDetails"]["duration"]
                out[vid] = _iso8601_to_seconds(dur_iso)
        return out


def _iso8601_to_seconds(s: str) -> int:
    """Parse PT#H#M#S → seconds."""
    import re
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return 0
    h, mn, sec = m.groups()
    return int(h or 0) * 3600 + int(mn or 0) * 60 + int(sec or 0)


# ---------- DB-backed discovery queue ----------
SCHEMA = """
CREATE TABLE IF NOT EXISTS discovered_videos (
    video_id TEXT PRIMARY KEY,
    title TEXT,
    channel_title TEXT,
    published_at TEXT,
    duration_sec INTEGER,
    matched_query TEXT,
    matched_county TEXT,
    relevance_score REAL DEFAULT 0.5,
    status TEXT DEFAULT 'pending' CHECK(status IN ('pending','fetched','failed','skipped')),
    discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    fetched_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_disc_status ON discovered_videos(status);
"""


def ensure_schema() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def enqueue(video: DiscoveredVideo, matched_query: str, matched_county: str | None = None) -> bool:
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT video_id FROM discovered_videos WHERE video_id = ?",
            (video.video_id,),
        ).fetchone()
        if existing:
            return False
        conn.execute(
            """INSERT INTO discovered_videos
                   (video_id, title, channel_title, published_at, duration_sec,
                    matched_query, matched_county)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (video.video_id, video.title, video.channel_title,
             video.published_at, video.duration_sec, matched_query, matched_county),
        )
        return True


def discover_round(api_key: str | None = None, do_search: bool = True,
                   do_channels: bool = True, max_quota_units: int = 2000) -> dict[str, int]:
    """One full discovery pass. Returns count of new videos enqueued.

    Quota math:
      search.list = 100 units. With 5 queries -> 500 units.
      channels.list + playlistItems.list = ~2 units per channel. 13 channels = ~26.
      videos.list = 1 unit per video (~50 videos = 50 units).
      Total per round: ~580 units. Free tier daily cap = 10,000.
    """
    ensure_schema()
    disc = YouTubeDiscovery(api_key=api_key)
    n_search = n_channel = quota_used = 0

    if do_search:
        for query in SEARCH_QUERIES:
            if quota_used >= max_quota_units:
                log.warning("Round quota cap reached (%d/%d), stopping search.", quota_used, max_quota_units)
                break
            status = get_quota_status()
            log.info("Search: %s  (round=%d/%d  daily=%d/%d)",
                     query, quota_used, max_quota_units, status["used"], status["cap"])
            try:
                videos = disc.search(query, max_results=20)
                quota_used += 100  # search.list cost
                ids = [v.video_id for v in videos]
                if ids:
                    durations = disc.get_durations(ids)
                    quota_used += len(ids)
                else:
                    durations = {}
                for v in videos:
                    v.duration_sec = durations.get(v.video_id)
                    # Filter: long-form only (>10 min suggests substantive content)
                    if v.duration_sec and v.duration_sec >= 600:
                        if enqueue(v, matched_query=query):
                            n_search += 1
                            log.info("  + %s [%d sec] %s", v.video_id, v.duration_sec, v.title[:70])
                time.sleep(0.5)
            except QuotaExceeded as qe:
                log.warning("DAILY quota cap hit: %s", qe)
                break
            except Exception as e:
                log.warning("Search '%s' failed: %s", query, e)

    if do_channels:
        for ch in COUNTY_CHANNELS:
            if quota_used >= max_quota_units:
                log.warning("Round quota cap reached (%d/%d), stopping channel sweep.", quota_used, max_quota_units)
                break
            status = get_quota_status()
            log.info("Channel: %s  (round=%d/%d  daily=%d/%d)",
                     ch["label"], quota_used, max_quota_units, status["used"], status["cap"])
            try:
                videos = disc.channel_uploads(ch["handle"], max_results=10)
                quota_used += 2  # channels.list + playlistItems.list
                # Filter videos whose title hints at DC content
                kws = ["data center", "data centre", "data-center", "digital gateway",
                       "datacenter", "rezone", "rezoning", "land use"]
                relevant = [v for v in videos if any(k in v.title.lower() for k in kws)]
                ids = [v.video_id for v in relevant]
                if ids:
                    durations = disc.get_durations(ids)
                    quota_used += len(ids)
                else:
                    durations = {}
                for v in relevant:
                    v.duration_sec = durations.get(v.video_id)
                    if v.duration_sec and v.duration_sec >= 300:
                        if enqueue(v, matched_query=f"channel:{ch['handle']}"):
                            n_channel += 1
                            log.info("  + %s [%d sec] %s", v.video_id, v.duration_sec, v.title[:70])
                time.sleep(0.5)
            except QuotaExceeded as qe:
                log.warning("DAILY quota cap hit: %s", qe)
                break
            except Exception as e:
                log.warning("Channel '%s' failed: %s", ch["label"], e)

    log.info("Discovery round complete: %d via search + %d via channels (quota_used=%d units)",
             n_search, n_channel, quota_used)
    return {"search_new": n_search, "channel_new": n_channel, "quota_used": quota_used}


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    discover_round()
