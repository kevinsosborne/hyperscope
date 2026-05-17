"""Good Neighbor Index computation + re-weighting."""
from __future__ import annotations

from typing import Iterable

from .cache import get_conn

DEFAULT_WEIGHTS = {
    "community_concerns": 0.25,
    "mitigations": 0.25,
    "best_practices_alignment": 0.25,
    "transparency": 0.25,
}


def compute_facility_total(axis_scores: dict, weights: dict[str, float] | None = None) -> int:
    """Each axis is 0-25; composite = sum of weighted axes scaled to 0-100."""
    w = weights or DEFAULT_WEIGHTS
    # When weights all equal 0.25 (default), sum of axis scores already yields 0-100.
    # For non-default weights we normalize: each axis 0-100 * weight, sum 0-100.
    raw = sum(axis_scores[k]["score"] * 4 * w[k] for k in w)
    return int(round(raw))


def aggregate_operator_gni(operator_id: int, weights: dict[str, float] | None = None) -> dict:
    """Weighted GNI for one operator across all its facilities."""
    w = weights or DEFAULT_WEIGHTS
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT f.id, f.mw_est, f.year_online,
                   s.community_concerns_score, s.mitigations_score,
                   s.best_practices_score, s.transparency_score, s.total_score
            FROM facilities f
            LEFT JOIN facility_scores s ON s.facility_id = f.id
            WHERE f.operator_id = ? AND s.total_score IS NOT NULL
            """,
            (operator_id,),
        ).fetchall()
    if not rows:
        return {"gni_total": None, "n_facilities": 0, "total_mw": 0.0}
    total_weight = 0.0
    accum = {"community_concerns": 0.0, "mitigations": 0.0,
             "best_practices_alignment": 0.0, "transparency": 0.0}
    total_mw = 0.0
    for r in rows:
        # Weight facilities by MW (capped at 200 MW so single mega-site doesn't dominate)
        # + recency boost for facilities online within 3 years.
        mw = min(r["mw_est"] or 10.0, 200.0)
        recency = 1.5 if r["year_online"] and r["year_online"] >= 2023 else 1.0
        wt = mw * recency
        total_weight += wt
        total_mw += (r["mw_est"] or 0.0)
        accum["community_concerns"]      += (r["community_concerns_score"] or 0) * 4 * wt
        accum["mitigations"]             += (r["mitigations_score"] or 0) * 4 * wt
        accum["best_practices_alignment"] += (r["best_practices_score"] or 0) * 4 * wt
        accum["transparency"]            += (r["transparency_score"] or 0) * 4 * wt
    # Normalize per axis to 0-100, then compose w/ user weights
    per_axis = {k: accum[k] / total_weight for k in accum}
    composite = sum(per_axis[k] * w[k] for k in w)
    return {
        "gni_total": int(round(composite)),
        "axis_weighted": per_axis,
        "n_facilities": len(rows),
        "total_mw": round(total_mw, 1),
    }


def reweight_leaderboard(weights: dict[str, float]) -> list[dict]:
    """Pure-math re-rank (no LLM call) using cached per-facility axis scores."""
    with get_conn() as conn:
        operators = conn.execute(
            "SELECT id, name, slug, color_hex, parent_company FROM operators"
        ).fetchall()
    out = []
    for op in operators:
        agg = aggregate_operator_gni(op["id"], weights)
        if agg.get("gni_total") is None:
            continue
        out.append({
            "operator_id": op["id"],
            "name": op["name"],
            "slug": op["slug"],
            "color_hex": op["color_hex"],
            "parent_company": op["parent_company"],
            **agg,
        })
    out.sort(key=lambda r: r["gni_total"], reverse=True)
    return out
