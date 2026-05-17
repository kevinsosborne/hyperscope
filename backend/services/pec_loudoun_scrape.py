"""Second-pass Loudoun County data-center authority: Piedmont Environmental
Council (PEC) web map at https://www.pecva.org/region/loudoun/existing-and-proposed-data-centers-a-web-map/.

Discovery chain (verified 2026-05-17):
  PEC page  ->  iframe to experience.arcgis.com/experience/24b6419605db432ea1eb72022c5856e8
  Experience item data  ->  dataSource_1 WEB_MAP itemId=9e1981bc8cd54faaa590e0ea985a1686
  Webmap operationalLayers  ->  "Data Centers Virginia" feature service:
      https://services3.arcgis.com/mTaShYKffyWc5uRb/arcgis/rest/services/Data_Centers_Virginia/FeatureServer/19

This statewide layer (444 records total) is owned by PEC's ArcGIS org
(orgId=mTaShYKffyWc5uRb). Of those, 201 are flagged Locality='Loudoun County'
(121 Existing + 80 Proposed) -- the latter is the unique value-add vs every
other source in the atlas (Baxtel, LOUDOUN registry, generic PEC NoVa feed all
skew to operating-only).

Field set (per layer schema):
    OBJECTID, PEC_ID, Locality, Name, Owner_Applicant, Street_Address,
    Parcel_ID, Acres, Building_Sq_Ft (string w/ commas), MW_reported,
    Construction_Type, Build_Status (Existing|Proposed), Notes,
    Tax_Map_link, Source_link, Lat, Long, Date_Updated, Updated_By, Watershed

Ingestion logic mirrors services/arcgis_enrich.py:
  - Pull all Loudoun County features via FeatureServer query, paginated
  - Dedupe against existing facilities: exact address match OR 300m haversine
    proximity OR name token-overlap. On match, enrich Loudoun-relevant fields
    (build_status from Build_Status, MW estimate if missing, parcel id, etc.)
    without overwriting a non-NULL field the row already has.
  - On no match, INSERT w/ arcgis_source='PEC_LOUDOUN', is_inventory_only=1.
    Distinct from arcgis_source='PEC' (generic NoVa feed) so the two passes
    are independently auditable.

Idempotent: re-running updates Date_Updated + Build_Status only; never
duplicates rows because match logic catches prior PEC_LOUDOUN inserts.

Run from backend/:
    python -m services.pec_loudoun_scrape
    python -m services.pec_loudoun_scrape --dry-run
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import re
import sqlite3
import sys
from typing import Any

import httpx

from .arcgis_enrich import (
    apply_migration,
    get_other_operator_id,
    haversine_m,
    normalize_address,
    normalize_name,
)
from .cache import get_conn

log = logging.getLogger("pec_loudoun_scrape")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


LAYER_URL = (
    "https://services3.arcgis.com/mTaShYKffyWc5uRb/arcgis/rest/services/"
    "Data_Centers_Virginia/FeatureServer/19"
)
SOURCE_PAGE = (
    "https://www.pecva.org/region/loudoun/"
    "existing-and-proposed-data-centers-a-web-map/"
)
ARCGIS_SOURCE_TAG = "PEC_LOUDOUN"
LOUDOUN_FILTER = "Locality='Loudoun County'"


def fetch_loudoun_features() -> list[dict]:
    """Paginate all Loudoun County features."""
    out: list[dict] = []
    offset = 0
    page = 500
    while True:
        params = {
            "where": LOUDOUN_FILTER,
            "outFields": "*",
            "outSR": 4326,
            "f": "json",
            "resultRecordCount": page,
            "resultOffset": offset,
        }
        r = httpx.get(LAYER_URL + "/query", params=params, timeout=180.0)
        r.raise_for_status()
        data = r.json()
        if "error" in data:
            raise RuntimeError(f"ArcGIS error: {data['error']}")
        feats = data.get("features") or []
        if not feats:
            break
        out.extend(feats)
        if not data.get("exceededTransferLimit") and len(feats) < page:
            break
        offset += len(feats)
        if offset > 5000:
            break
    log.info("[PEC_LOUDOUN] fetched %d Loudoun features", len(out))
    return out


def _parse_sq_ft(s: str | None) -> float | None:
    if not s:
        return None
    try:
        return float(re.sub(r"[^\d.]", "", str(s)))
    except (ValueError, TypeError):
        return None


def _parse_date(d: Any) -> str | None:
    """Date_Updated comes back as either ms-since-epoch (int) or ISO string."""
    if d is None:
        return None
    if isinstance(d, (int, float)):
        try:
            return dt.datetime.fromtimestamp(d / 1000.0, tz=dt.timezone.utc).date().isoformat()
        except (OSError, ValueError, OverflowError):
            return None
    s = str(d).strip()
    return s[:10] if s else None


def _coalesce_lat_lng(a: dict, g: dict | None) -> tuple[float | None, float | None]:
    """Layer ships both string Lat + double Lat1 + geometry. Take geometry first
    (canonical), then Lat1, then string Lat parsed as float."""
    lat = lng = None
    if g:
        lat, lng = g.get("y"), g.get("x")
    if lat is None:
        lat = a.get("Lat1")
    if lat is None:
        try:
            lat = float(a.get("Lat")) if a.get("Lat") else None
        except (ValueError, TypeError):
            lat = None
    if lng is None:
        try:
            lng = float(a.get("Long")) if a.get("Long") is not None else None
        except (ValueError, TypeError):
            lng = None
    return lat, lng


def find_loudoun_match(
    conn: sqlite3.Connection,
    *,
    lat: float,
    lng: float,
    name: str | None,
    address: str | None,
    parcel: str | None,
    tight_radius_m: float = 75.0,
) -> int | None:
    """Loudoun-specific match logic. Loudoun is the densest DC cluster in the
    country, so the generic 300m proximity match in arcgis_enrich.py over-merges
    distinct adjacent facilities. Ranked match cascade:

      1. EXACT GPIN parcel match  (Loudoun parcels are 12-digit unique IDs;
         the LOUDOUN registry already populates gpin_parcel for ~56 rows)
      2. EXACT normalized address match
      3. EXACT normalized name match (rare for LLC names but useful for ops)
      4. Tight haversine match (<75m) AND name/address token overlap
      5. Otherwise: no match -> insert as new PEC_LOUDOUN row

    Crucially does NOT auto-match on proximity alone, because a 300m radius
    sweeps in 3-5 other Ashburn buildings in the same campus."""
    rows = conn.execute(
        "SELECT id, name, address, lat, lng, gpin_parcel FROM facilities "
        "WHERE county='Loudoun' OR (lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?)",
        (lat - 0.05, lat + 0.05, lng - 0.05, lng + 0.05),
    ).fetchall()
    norm_name = normalize_name(name)
    norm_addr = normalize_address(address)
    parcel_clean = (parcel or "").strip()

    # Pass 1: parcel match (most authoritative when both sources have it)
    if parcel_clean:
        for r in rows:
            if r["gpin_parcel"] and r["gpin_parcel"].strip() == parcel_clean:
                return r["id"]

    # Pass 2: exact normalized address
    if norm_addr:
        for r in rows:
            if r["address"] and normalize_address(r["address"]) == norm_addr:
                return r["id"]

    # Pass 3: exact normalized name
    if norm_name and len(norm_name) >= 8:
        for r in rows:
            if r["name"] and normalize_name(r["name"]) == norm_name:
                return r["id"]

    # Pass 4: tight proximity + token overlap
    best_id, best_dist = None, 1e9
    for r in rows:
        if r["lat"] is None or r["lng"] is None:
            continue
        d = haversine_m(lat, lng, r["lat"], r["lng"])
        if d > tight_radius_m or d >= best_dist:
            continue
        rn = normalize_name(r["name"] or "")
        ra = normalize_address(r["address"] or "")
        # Require at least one shared token between names OR address numbers
        name_overlap = bool(norm_name and rn and
                            set(norm_name.split()) & set(rn.split())
                            - {"data", "center", "llc", "inc", "the", "of"})
        addr_overlap = False
        if norm_addr and ra:
            num_pec = re.match(r"^\d+", norm_addr)
            num_db = re.match(r"^\d+", ra)
            if num_pec and num_db and num_pec.group() == num_db.group():
                addr_overlap = True
        if name_overlap or addr_overlap:
            best_id, best_dist = r["id"], d

    return best_id


def _normalize_build_status(bs: str | None) -> str | None:
    """Map PEC's Build_Status into the operational_status convention used by
    the rest of the atlas (e.g. 'Operating', 'Proposed', 'Under Construction').
    PEC only uses Existing|Proposed; we map Existing+Operating Construction_Type
    to 'Operating' to align."""
    if not bs:
        return None
    bs = bs.strip()
    return "Operating" if bs == "Existing" else bs  # 'Proposed' stays


def upsert_from_pec_loudoun(
    conn: sqlite3.Connection,
    feat: dict,
    other_op_id: int,
    dry_run: bool = False,
) -> tuple[str, dict]:
    a = feat.get("attributes", {})
    g = feat.get("geometry")
    lat, lng = _coalesce_lat_lng(a, g)
    if lat is None or lng is None:
        return "skip_no_geom", {}

    name = (a.get("Name") or "").strip() or f"PEC Loudoun DC {a.get('OBJECTID')}"
    owner = (a.get("Owner_Applicant") or "").strip() or None
    # Many PEC rows leave Name as the legal LLC and Owner_Applicant as the
    # familiar operator (Amazon, Edgecore, etc.). Use the operator-named form
    # as the public-facing name when the registered Name is just an LLC string.
    if owner and re.search(r"\bLLC\b|\bL\.L\.C\.|\bINC\b|\bCORP\b", name, re.I):
        display_name = f"{owner} ({name})"
    else:
        display_name = name

    address = (a.get("Street_Address") or "").strip() or None
    # Parcel_ID is declared esriFieldTypeString but a few rows store as float; canonicalize.
    raw_parcel = a.get("Parcel_ID")
    if raw_parcel is None:
        parcel = None
    elif isinstance(raw_parcel, float):
        parcel = f"{int(raw_parcel):012d}" if raw_parcel and raw_parcel.is_integer() else f"{raw_parcel:.0f}"
    else:
        parcel = str(raw_parcel).strip() or None
    build_status_raw = (a.get("Build_Status") or "").strip() or None
    operational_status = _normalize_build_status(build_status_raw)
    construction_type = (a.get("Construction_Type") or "").strip() or None
    permit_status = construction_type  # Construction_Type ('New','Expansion','Redevelopment','Complete') is closer to permit_status semantics than building_status
    bsf = _parse_sq_ft(a.get("Building_Sq_Ft"))
    mw = a.get("MW_reported")
    source_link = (a.get("Source_link") or "").strip() or SOURCE_PAGE
    update_date = _parse_date(a.get("Date_Updated"))
    object_id = str(a.get("OBJECTID"))
    pec_id = (a.get("PEC_ID") or "").strip() or None

    debug = {
        "object_id": object_id,
        "pec_id": pec_id,
        "name": display_name,
        "address": address,
        "lat": lat,
        "lng": lng,
        "build_status": build_status_raw,
        "operational_status": operational_status,
        "construction_type": construction_type,
        "mw_reported": mw,
        "building_sq_ft": bsf,
        "parcel": parcel,
        "update_date": update_date,
    }

    fid = find_loudoun_match(
        conn, lat=lat, lng=lng, name=display_name,
        address=address, parcel=parcel,
    )

    if fid is not None:
        # Enrich, do not overwrite. Only fill NULLs and tag the second-pass
        # source. NEVER clobber a primary-source field (Baxtel or LOUDOUN).
        if dry_run:
            return "enriched", {**debug, "matched_facility_id": fid}
        conn.execute(
            """UPDATE facilities SET
                  operational_status = COALESCE(operational_status, ?),
                  building_status = COALESCE(building_status, ?),
                  permit_status = COALESCE(permit_status, ?),
                  mw_est = COALESCE(mw_est, ?),
                  planned_gfa = COALESCE(planned_gfa, ?),
                  gpin_parcel = COALESCE(gpin_parcel, ?),
                  pec_jurisdiction = COALESCE(pec_jurisdiction, ?),
                  arcgis_update_date = COALESCE(arcgis_update_date, ?),
                  arcgis_source = CASE
                      WHEN arcgis_source IS NULL OR arcgis_source = ''
                          THEN ?
                      WHEN arcgis_source LIKE '%PEC_LOUDOUN%'
                          THEN arcgis_source
                      ELSE arcgis_source || ',' || ?
                  END,
                  arcgis_object_id = COALESCE(arcgis_object_id, ?),
                  address = COALESCE(address, ?)
               WHERE id = ?""",
            (
                operational_status,
                build_status_raw,
                permit_status,
                mw,
                bsf,
                parcel,
                "Loudoun County",
                update_date,
                ARCGIS_SOURCE_TAG,
                ARCGIS_SOURCE_TAG,
                object_id,
                address,
                fid,
            ),
        )
        return "enriched", {**debug, "matched_facility_id": fid}

    if dry_run:
        return "inserted", debug

    conn.execute(
        """INSERT INTO facilities
              (name, operator_id, county, state, lat, lng, address,
               mw_est, year_online, source_url,
               is_inventory_only, arcgis_source, arcgis_object_id,
               operational_status, building_status, permit_status,
               planned_gfa, gpin_parcel, pec_jurisdiction,
               arcgis_update_date)
           VALUES (?, ?, 'Loudoun', 'VA', ?, ?, ?,
                   ?, NULL, ?,
                   1, ?, ?,
                   ?, ?, ?,
                   ?, ?, ?,
                   ?)""",
        (
            display_name, other_op_id, lat, lng, address,
            mw, source_link,
            ARCGIS_SOURCE_TAG, object_id,
            operational_status, build_status_raw, permit_status,
            bsf, parcel, "Loudoun County",
            update_date,
        ),
    )
    return "inserted", debug


def run(*, dry_run: bool = False, sample_n: int = 5) -> dict:
    feats = fetch_loudoun_features()
    counts = {
        "fetched": len(feats),
        "enriched": 0,
        "inserted": 0,
        "skip_no_geom": 0,
        "error": 0,
        "existing": 0,
        "proposed": 0,
    }
    samples: list[dict] = []

    with get_conn() as conn:
        apply_migration(conn)
        other_op_id = get_other_operator_id(conn)
        for f in feats:
            try:
                res, dbg = upsert_from_pec_loudoun(
                    conn, f, other_op_id, dry_run=dry_run
                )
                counts[res] = counts.get(res, 0) + 1
                bs = (f.get("attributes", {}).get("Build_Status") or "").strip()
                if bs == "Existing":
                    counts["existing"] += 1
                elif bs == "Proposed":
                    counts["proposed"] += 1
                if dbg and len(samples) < sample_n:
                    samples.append({"action": res, **dbg})
            except Exception as e:
                log.warning("row error: %s (attrs=%s)", e, f.get("attributes"))
                counts["error"] += 1

    counts["samples"] = samples
    return counts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="Fetch + classify but do not write to DB")
    ap.add_argument("--sample-n", type=int, default=5)
    args = ap.parse_args()

    out = run(dry_run=args.dry_run, sample_n=args.sample_n)

    log.info("=" * 60)
    log.info("PEC_LOUDOUN ingestion summary (dry_run=%s)", args.dry_run)
    log.info("  Total Loudoun records fetched : %d", out["fetched"])
    log.info("  Build_Status 'Existing'        : %d", out["existing"])
    log.info("  Build_Status 'Proposed'        : %d", out["proposed"])
    log.info("  -> Enriched existing facility  : %d", out["enriched"])
    log.info("  -> Inserted new facility       : %d", out["inserted"])
    log.info("  -> Skipped (no geometry)       : %d", out["skip_no_geom"])
    log.info("  -> Errors                      : %d", out["error"])
    log.info("=" * 60)
    log.info("Sample rows (first %d):", len(out["samples"]))
    for s in out["samples"]:
        log.info("  %s", json.dumps(s, default=str))

    print(json.dumps({k: v for k, v in out.items() if k != "samples"}, indent=2))
    return 0 if out["fetched"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
