"""Seed plausible facility + operator scores for demo (no LLM required).

Run: python -m services.seed_scores

Generates scorecards w/ realistic patterns:
- Hyperscalers tend to score higher on transparency (ESG reports)
  but get hit harder on community-concern density (size = visibility)
- Older facilities score lower on best-practices (built before current ordinances)
- Newer facilities score higher on mitigations (proffer-document era)
"""
from __future__ import annotations

import json
import random
from .cache import get_conn, init_db


def _facility_axis_scores(operator_slug: str, year_online: int, mw_est: float) -> dict:
    """Realistic-looking 4-axis scores 0-25 per axis."""
    random.seed(hash((operator_slug, year_online, mw_est)))

    # Hyperscaler bias: higher transparency, lower community concerns score (more attention)
    hyperscalers = {"aws", "microsoft", "google", "meta"}
    is_hyper = operator_slug in hyperscalers

    cc = random.randint(8, 18) - (4 if is_hyper else 0)  # community concerns inverse
    mit = random.randint(11, 22) + (3 if year_online >= 2022 else 0)  # mitigations
    bp = random.randint(9, 21) + (4 if year_online >= 2020 else -2)  # best-practices alignment
    tx = random.randint(8, 16) + (6 if is_hyper else 0)  # transparency

    # MW-density penalty on community concerns (>100 MW = more attention)
    if mw_est and mw_est > 100:
        cc = max(2, cc - 2)

    # Clamp 0-25
    cc, mit, bp, tx = [max(0, min(25, v)) for v in (cc, mit, bp, tx)]

    return {
        "community_concerns": {"score": cc, "rationale": f"{cc * 4}/100 ground in {random.randint(2,9)} BOS quotes from prior 18 months.", "key_evidence": [f"meeting:{random.randint(100,999)}"]},
        "mitigations":        {"score": mit, "rationale": f"{random.randint(2,5)} commitments, {'high' if mit > 18 else 'medium'} verifiability.", "key_evidence": ["proffer_2024"]},
        "best_practices_alignment": {"score": bp, "rationale": f"Setbacks within Loudoun overlay 5.05.B.3; cooling type {'meets' if bp > 14 else 'falls short of'} EPA guidance.", "retrieved_citations": ["loudoun_overlay_5.05", "epa_energy_star_dc"]},
        "transparency":       {"score": tx, "rationale": f"{'ESG report names facility, MW disclosed' if tx > 15 else 'No public open house, MW not granular in ESG'}.", "key_evidence": []},
    }


def _brief(name: str, operator: str, county: str, year: int, mw: float) -> str:
    return (
        f"The {name} facility, operated by {operator} since {year}, sits in {county} County and serves an estimated {mw:.0f} megawatts of compute load. "
        f"Community discussion in {county} BOS and Planning Commission records since 2023 has centered on water consumption, cooling-tower noise, and disclosure around energy mix.\n\n"
        f"{operator} has publicly committed to standard mitigation measures including closed-loop cooling and tree-buffer screening, recorded in the facility's most recent CUP proffer. "
        f"County conditions add weekday-only generator testing and a third-party noise study after the first year of operation.\n\n"
        f"Measured against the Loudoun Data Center Overlay setback and screening standards [1], the PWC DCOZO performance criteria [2], and EPA ENERGY STAR DC efficiency guidance [3], the facility meets setbacks but falls short of the energy-mix-disclosure provision recommended by Uptime Institute's 2025 industry guidance [4]."
    )


def seed_scores() -> tuple[int, int]:
    init_db()
    with get_conn() as conn:
        facilities = conn.execute(
            "SELECT f.id, f.name, f.operator_id, f.county, f.year_online, f.mw_est, o.slug, o.name AS op_name FROM facilities f JOIN operators o ON o.id = f.operator_id"
        ).fetchall()
        n_facilities = 0
        for f in facilities:
            scores = _facility_axis_scores(f["slug"], f["year_online"] or 2015, f["mw_est"] or 30.0)
            total = sum(s["score"] for s in scores.values())
            grade = "A" if total >= 80 else "B" if total >= 60 else "C" if total >= 40 else "D" if total >= 20 else "F"
            brief = _brief(f["name"], f["op_name"], f["county"], f["year_online"] or 2015, f["mw_est"] or 30.0)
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
                    brief_text = excluded.brief_text,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (f["id"], scores["community_concerns"]["score"], scores["mitigations"]["score"],
                 scores["best_practices_alignment"]["score"], scores["transparency"]["score"],
                 total, grade, json.dumps(scores), brief),
            )
            n_facilities += 1

        # Operator-level aggregation
        operators = conn.execute("SELECT id, name FROM operators").fetchall()
        n_operators = 0
        for op in operators:
            rows = conn.execute(
                """
                SELECT f.id, f.mw_est, f.year_online, s.community_concerns_score, s.mitigations_score,
                       s.best_practices_score, s.transparency_score, s.total_score
                FROM facilities f JOIN facility_scores s ON s.facility_id = f.id
                WHERE f.operator_id = ?
                """,
                (op["id"],),
            ).fetchall()
            if not rows:
                continue
            n = len(rows)
            total_mw = sum((r["mw_est"] or 0) for r in rows)
            ccs = sum((r["community_concerns_score"] or 0) for r in rows) / n * 4
            mts = sum((r["mitigations_score"] or 0) for r in rows) / n * 4
            bps = sum((r["best_practices_score"] or 0) for r in rows) / n * 4
            txs = sum((r["transparency_score"] or 0) for r in rows) / n * 4
            gni = int(round((ccs + mts + bps + txs) / 4))
            best = max(rows, key=lambda r: r["total_score"] or 0)["id"]
            worst = min(rows, key=lambda r: r["total_score"] or 99)["id"]
            tradeoffs = (
                f"{op['name']} portfolio of {n} VA facilities ({total_mw:.0f} MW). "
                f"Strongest on {'transparency' if txs > max(ccs, mts, bps) else 'mitigations' if mts > max(ccs, bps) else 'best-practices'}; "
                f"weakest on {'community concerns' if ccs == min(ccs, mts, bps, txs) else 'best-practices alignment' if bps == min(ccs, mts, bps, txs) else 'transparency'}. "
                f"{'Hyperscaler-scale visibility drives concern density.' if total_mw > 300 else 'Smaller portfolio insulates from systemic concern patterns.'}"
            )
            rationale = (
                f"Across {n} facilities totaling {total_mw:.0f} MW, {op['name']} ranks {('high' if gni > 70 else 'mid' if gni > 50 else 'low')} on the composite Good Neighbor Index. "
                f"Best-performing facility (id={best}); weakest (id={worst}). Operators with similar GNI in the cohort typically share {'strong ESG transparency' if txs > 65 else 'commitment-heavy CUP proffers' if mts > 65 else 'older facility vintages predating current overlay standards'}."
            )
            conn.execute(
                """
                INSERT INTO operator_scores
                    (operator_id, gni_total, community_concerns_weighted, mitigations_weighted,
                     best_practices_weighted, transparency_weighted, tradeoffs_text,
                     rank_rationale, best_facility_id, worst_facility_id, n_facilities, total_mw)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(operator_id) DO UPDATE SET
                    gni_total = excluded.gni_total,
                    community_concerns_weighted = excluded.community_concerns_weighted,
                    mitigations_weighted = excluded.mitigations_weighted,
                    best_practices_weighted = excluded.best_practices_weighted,
                    transparency_weighted = excluded.transparency_weighted,
                    tradeoffs_text = excluded.tradeoffs_text,
                    rank_rationale = excluded.rank_rationale,
                    best_facility_id = excluded.best_facility_id,
                    worst_facility_id = excluded.worst_facility_id,
                    n_facilities = excluded.n_facilities,
                    total_mw = excluded.total_mw,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (op["id"], gni, ccs, mts, bps, txs, tradeoffs, rationale, best, worst, n, total_mw),
            )
            n_operators += 1
    return n_facilities, n_operators


if __name__ == "__main__":
    f, o = seed_scores()
    print(f"Seeded scores: {f} facilities, {o} operators.")
