"""Run Best-Practices Auditor on every demo facility w/ Vertex RAG grounding.

Generates JLARC-cited axis scores + saves to facility_scores.axis_rationale_json
+ persists citation list as facility_scores.brief_text appendix (until we add
a dedicated citations table).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from dotenv import load_dotenv

from .cache import get_conn

log = logging.getLogger("pre_cache_bp_auditor")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def run() -> dict:
    load_dotenv()
    # Override region to where the RAG corpus lives
    os.environ['GCP_REGION'] = os.environ.get('GCP_REGION', 'us-east5')
    from pipelines.runner import _node_best_practices_auditor

    stats = {"facilities_processed": 0, "citations_total": 0, "failed": 0}

    with get_conn() as conn:
        facilities = conn.execute(
            """SELECT f.id, f.name, f.county, f.mw_est, f.year_online,
                      o.name AS operator_name
               FROM facilities f
               JOIN operators o ON o.id = f.operator_id
               WHERE (SELECT COUNT(*) FROM concerns WHERE facility_id = f.id) > 0
               ORDER BY (SELECT COUNT(*) FROM concerns WHERE facility_id = f.id) DESC"""
        ).fetchall()
        log.info("Auditing %d facilities w/ Vertex RAG (JLARC)", len(facilities))

    for f in facilities:
        with get_conn() as conn:
            concerns = [dict(r) for r in conn.execute(
                "SELECT quote, speaker, category, sentiment FROM concerns WHERE facility_id = ? LIMIT 15",
                (f["id"],),
            ).fetchall()]
            mitigations = [dict(r) for r in conn.execute(
                "SELECT text, category, committer, verifiability FROM mitigations WHERE facility_id = ?",
                (f["id"],),
            ).fetchall()]

        facility = dict(f)
        log.info("Auditing: %s (%d concerns)", facility["name"][:60], len(concerns))
        try:
            result = asyncio.run(_node_best_practices_auditor(facility, concerns, mitigations))
        except Exception as e:
            log.warning("  FAIL: %s", str(e)[:200])
            stats["failed"] += 1
            continue

        axes = result.get("axes", {})
        citations = result.get("citations", [])
        total = result.get("total_0_100") or sum(a.get("score", 0) for a in axes.values())
        grade = result.get("letter_grade") or (
            "A" if total >= 80 else "B" if total >= 60 else "C" if total >= 40 else "D" if total >= 20 else "F"
        )

        # Embed citations in axis_rationale_json so frontend can render them
        full_payload = {**axes, "_citations": citations}

        with get_conn() as conn:
            conn.execute(
                """INSERT INTO facility_scores
                       (facility_id, community_concerns_score, mitigations_score,
                        best_practices_score, transparency_score, total_score,
                        letter_grade, axis_rationale_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(facility_id) DO UPDATE SET
                       community_concerns_score = excluded.community_concerns_score,
                       mitigations_score        = excluded.mitigations_score,
                       best_practices_score     = excluded.best_practices_score,
                       transparency_score       = excluded.transparency_score,
                       total_score              = excluded.total_score,
                       letter_grade             = excluded.letter_grade,
                       axis_rationale_json      = excluded.axis_rationale_json,
                       updated_at               = CURRENT_TIMESTAMP""",
                (f["id"],
                 axes.get("community_concerns", {}).get("score", 12),
                 axes.get("mitigations", {}).get("score", 14),
                 axes.get("best_practices_alignment", {}).get("score", 12),
                 axes.get("transparency", {}).get("score", 12),
                 total, grade, json.dumps(full_payload)),
            )
        stats["facilities_processed"] += 1
        stats["citations_total"] += len(citations)
        log.info("  OK %d/%s · %d citations", total, grade, len(citations))

    return stats


if __name__ == "__main__":
    s = run()
    print(f"\n{s}")
