"""SQLite cache + atlas read/write."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

DEFAULT_PATH = os.getenv("SQLITE_PATH", "./data/atlas.sqlite")
MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
MIGRATION = MIGRATIONS_DIR / "001_initial.sql"
# Migrations that are pure CREATE IF NOT EXISTS (additive, idempotent) are
# safe to run on every startup. ALTER-based migrations (002) must NOT be in
# this list — they fail on repeat application.
SAFE_IDEMPOTENT_MIGRATIONS = [MIGRATIONS_DIR / "003_news.sql"]


@contextmanager
def get_conn(path: str | None = None) -> sqlite3.Connection:
    db_path = path or DEFAULT_PATH
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


def init_db(path: str | None = None) -> None:
    """Run the initial migration + any safe-idempotent migrations."""
    with get_conn(path) as conn:
        with open(MIGRATION, "r", encoding="utf-8") as f:
            conn.executescript(f.read())
        for m in SAFE_IDEMPOTENT_MIGRATIONS:
            if m.exists():
                with open(m, "r", encoding="utf-8") as f:
                    conn.executescript(f.read())


def list_facilities(filters: dict[str, Any] | None = None) -> list[dict]:
    where = []
    params: list[Any] = []
    filters = filters or {}
    if filters.get("operator_slug"):
        where.append("o.slug = ?")
        params.append(filters["operator_slug"])
    if filters.get("county"):
        where.append("f.county = ?")
        params.append(filters["county"])
    if filters.get("year_max"):
        where.append("f.year_online <= ?")
        params.append(filters["year_max"])
    sql = """
        SELECT f.id, f.name, f.county, f.state, f.lat, f.lng, f.mw_est,
               f.year_online, f.parent_campus, f.serving_utility,
               f.is_inventory_only, f.arcgis_source, f.operational_status,
               f.building_status, f.permit_status,
               o.name AS operator_name, o.slug AS operator_slug, o.color_hex
        FROM facilities f
        LEFT JOIN operators o ON o.id = f.operator_id
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY f.mw_est DESC NULLS LAST, f.name"
    with get_conn() as conn:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]


def get_facility(facility_id: int) -> dict | None:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT f.*, o.name AS operator_name, o.slug AS operator_slug, o.color_hex
            FROM facilities f
            LEFT JOIN operators o ON o.id = f.operator_id
            WHERE f.id = ?
            """,
            (facility_id,),
        ).fetchone()
        if not row:
            return None
        facility = dict(row)
        facility["concerns"] = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.*, m.title AS meeting_title, m.meeting_date, m.youtube_url
                FROM concerns c
                LEFT JOIN meetings m ON m.id = c.meeting_id
                WHERE c.facility_id = ?
                ORDER BY c.sentiment ASC
                """,
                (facility_id,),
            ).fetchall()
        ]
        facility["mitigations"] = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM mitigations WHERE facility_id = ? ORDER BY source_date DESC",
                (facility_id,),
            ).fetchall()
        ]
        score_row = conn.execute(
            "SELECT * FROM facility_scores WHERE facility_id = ?", (facility_id,)
        ).fetchone()
        if score_row:
            score = dict(score_row)
            if score.get("axis_rationale_json"):
                score["axis_rationale"] = json.loads(score["axis_rationale_json"])
            facility["score"] = score
        # News articles tagged to this facility (best-effort; table may not exist
        # in old DBs). Newest first.
        try:
            facility["news"] = [
                dict(r)
                for r in conn.execute(
                    """SELECT id, facility_id, county, title, source, url,
                              published_date, snippet, fetched_at
                       FROM news_articles
                       WHERE facility_id = ?
                       ORDER BY (published_date IS NULL), published_date DESC,
                                fetched_at DESC
                       LIMIT 25""",
                    (facility_id,),
                ).fetchall()
            ]
        except sqlite3.OperationalError:
            facility["news"] = []
        return facility


def list_operators_with_scores() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT o.id, o.name, o.slug, o.color_hex, o.is_hyperscaler, o.parent_company,
                   s.gni_total, s.community_concerns_weighted, s.mitigations_weighted,
                   s.best_practices_weighted, s.transparency_weighted,
                   s.tradeoffs_text, s.n_facilities, s.total_mw
            FROM operators o
            LEFT JOIN operator_scores s ON s.operator_id = o.id
            ORDER BY s.gni_total DESC NULLS LAST, o.name
            """
        ).fetchall()
        return [dict(r) for r in rows]


def upsert_mitigation(facility_id: int, text: str, *, category: str, committer: str,
                       source_type: str, source_url: str | None = None,
                       source_date: str | None = None,
                       verifiability: str = "medium") -> int:
    """Insert one mitigation/commitment row. Dedupe by exact (facility_id, text)."""
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM mitigations WHERE facility_id = ? AND text = ? LIMIT 1",
            (facility_id, text),
        ).fetchone()
        if existing:
            return existing["id"]
        cur = conn.execute(
            """INSERT INTO mitigations (facility_id, text, category, committer,
                                        source_type, source_url, source_date, verifiability)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (facility_id, text, category, committer, source_type,
             source_url, source_date, verifiability),
        )
        return cur.lastrowid


def upsert_concern(facility_id: int, meeting_id: int | None, **fields) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO concerns (facility_id, meeting_id, quote, speaker,
                                  timestamp_start, category, sentiment, confidence)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                facility_id, meeting_id,
                fields["quote"], fields.get("speaker"),
                fields.get("timestamp_start"), fields["category"],
                fields.get("sentiment"), fields.get("confidence"),
            ),
        )
        return cur.lastrowid


def save_pipeline_events(pipeline_type: str, target_key: str, events: list[dict]) -> None:
    """Persist a recorded SSE event tape for later replay.

    Keyed by (pipeline_type, target_key); latest cached tape wins. Older
    cached tapes for the same target are evicted so the table doesn't grow.
    """
    import time as _time
    job_id = f"cache_{pipeline_type}_{target_key}_{int(_time.time())}"
    with get_conn() as conn:
        conn.execute(
            "DELETE FROM pipeline_runs WHERE pipeline_type = ? AND target_id = ? AND job_id LIKE 'cache_%'",
            (pipeline_type, target_key),
        )
        conn.execute(
            """INSERT INTO pipeline_runs (job_id, pipeline_type, target_id, status,
                                          completed_at, events_json)
               VALUES (?, ?, ?, 'complete', CURRENT_TIMESTAMP, ?)""",
            (job_id, pipeline_type, target_key, json.dumps(events)),
        )


def load_pipeline_events(pipeline_type: str, target_key: str) -> list[dict] | None:
    """Look up a cached event tape; returns None if no replay available."""
    with get_conn() as conn:
        row = conn.execute(
            """SELECT events_json FROM pipeline_runs
               WHERE pipeline_type = ? AND target_id = ? AND status = 'complete'
                 AND job_id LIKE 'cache_%'
               ORDER BY completed_at DESC LIMIT 1""",
            (pipeline_type, target_key),
        ).fetchone()
        if not row or not row["events_json"]:
            return None
        return json.loads(row["events_json"])


def upsert_facility_score(facility_id: int, scores: dict, brief: str | None = None) -> None:
    total = sum([
        scores["community_concerns"]["score"],
        scores["mitigations"]["score"],
        scores["best_practices_alignment"]["score"],
        scores["transparency"]["score"],
    ])
    grade = "A" if total >= 80 else "B" if total >= 60 else "C" if total >= 40 else "D" if total >= 20 else "F"
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO facility_scores
                (facility_id, community_concerns_score, mitigations_score,
                 best_practices_score, transparency_score, total_score, letter_grade,
                 axis_rationale_json, brief_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(facility_id) DO UPDATE SET
                community_concerns_score = excluded.community_concerns_score,
                mitigations_score = excluded.mitigations_score,
                best_practices_score = excluded.best_practices_score,
                transparency_score = excluded.transparency_score,
                total_score = excluded.total_score,
                letter_grade = excluded.letter_grade,
                axis_rationale_json = excluded.axis_rationale_json,
                brief_text = COALESCE(excluded.brief_text, brief_text),
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                facility_id,
                scores["community_concerns"]["score"],
                scores["mitigations"]["score"],
                scores["best_practices_alignment"]["score"],
                scores["transparency"]["score"],
                total, grade, json.dumps(scores), brief,
            ),
        )
