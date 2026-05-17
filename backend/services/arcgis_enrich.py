"""Enrich the facilities atlas with three free public ArcGIS data sources:

  1. PEC (Piedmont Environmental Council) — Northern VA Data Centers, 265 records
     URL: services5.arcgis.com/6MUPhDX27Ne3DNOw/.../Data_Centers/FeatureServer/0

  2. PWC (Prince William County) — Data Center Buildings, 234 records, live
     URL: gisweb.pwcva.gov/.../Build_Out_Analysis/MapServer/9
     Includes BuildingStatus, PermitStatus, GFA (planned/approved/permitted/REA-taxed),
     GPIN parcel, EnergovID, PlanningCaseNumber, DCOOD (overlay flag)

  3. Loudoun County — Data Centers w/ Permits (4.14.26 snapshot), 72 records
     URL: services2.arcgis.com/SbxFMy5nFd6wmwCw/.../Data_Center_Project/FeatureServer/1
     Includes Operational_Status, Physical_Address_1, native Latitude/Longitude

For each source: fetch all features → dedupe against existing facilities by
proximity + name → either enrich the matched row OR insert new w/
is_inventory_only=1 (no scoring, no panel-on-click; just a marker).

Run from backend/:
    python -m services.arcgis_enrich
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

import httpx

from .cache import get_conn

log = logging.getLogger("arcgis_enrich")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


SOURCES = [
    {
        "key": "PWC",
        "url": "https://gisweb.pwcva.gov/arcgis/rest/services/Planning/Build_Out_Analysis/MapServer/9/query",
        "params": {"where": "1=1", "outFields": "*", "outSR": 4326, "f": "json", "resultRecordCount": 50},
        "default_county": "Prince William",
    },
    {
        "key": "PEC",
        "url": "https://services5.arcgis.com/6MUPhDX27Ne3DNOw/arcgis/rest/services/Data_Centers/FeatureServer/0/query",
        "params": {"where": "1=1", "outFields": "*", "outSR": 4326, "f": "json", "resultRecordCount": 1000},
        "default_county": None,
    },
    {
        "key": "LOUDOUN",
        "url": "https://services2.arcgis.com/SbxFMy5nFd6wmwCw/arcgis/rest/services/Data_Center_Project/FeatureServer/1/query",
        "params": {"where": "1=1", "outFields": "*", "outSR": 4326, "f": "json", "resultRecordCount": 1000},
        "default_county": "Loudoun",
    },
]


def apply_migration(conn: sqlite3.Connection) -> None:
    sql_path = Path(__file__).resolve().parent.parent / "migrations" / "002_arcgis.sql"
    if not sql_path.exists():
        log.warning("migration 002_arcgis.sql missing; skipping")
        return
    text = sql_path.read_text(encoding="utf-8")
    for stmt in text.split(";"):
        s = stmt.strip()
        if not s or s.startswith("--"):
            continue
        try:
            conn.execute(s)
        except sqlite3.OperationalError as e:
            msg = str(e).lower()
            if "duplicate column" in msg or "already exists" in msg:
                continue
            raise


def fetch_source(key: str, url: str, params: dict[str, Any]) -> list[dict]:
    """Page through an ArcGIS FeatureServer / MapServer layer."""
    out: list[dict] = []
    offset = 0
    while True:
        q = {**params, "resultOffset": offset}
        r = httpx.get(url, params=q, timeout=180.0)
        r.raise_for_status()
        data = r.json()
        feats = data.get("features") or []
        if not feats:
            break
        out.extend(feats)
        if not data.get("exceededTransferLimit"):
            break
        offset += len(feats)
        if offset > 5000:  # safety
            break
    log.info("[%s] fetched %d features", key, len(out))
    return out


def normalize_address(addr: str | None) -> str:
    if not addr:
        return ""
    a = addr.lower().strip()
    a = re.sub(r"\s+", " ", a)
    a = re.sub(r"\b(suite|ste|bldg|building|unit)\s*[\w-]+", "", a)
    a = re.sub(r"[^a-z0-9 ]", "", a)
    return a.strip()


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def normalize_name(name: str | None) -> str:
    if not name:
        return ""
    n = name.lower().strip()
    n = re.sub(r"\s+", " ", n)
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    return n.strip()


def find_existing_match(conn: sqlite3.Connection, *, lat: float, lng: float,
                        name: str | None, address: str | None,
                        radius_m: float = 300.0) -> int | None:
    """Return facility.id if (lat,lng) within radius OR address normalize match OR
    name token-overlap > 0.7 with an existing facility."""
    rows = conn.execute(
        "SELECT id, name, address, lat, lng FROM facilities"
    ).fetchall()
    norm_name = normalize_name(name)
    norm_addr = normalize_address(address)
    best_id, best_dist = None, 1e9
    for r in rows:
        d = haversine_m(lat, lng, r["lat"], r["lng"])
        if d < radius_m and d < best_dist:
            best_id, best_dist = r["id"], d
        if norm_addr and r["address"] and normalize_address(r["address"]) == norm_addr:
            return r["id"]
        if norm_name and r["name"]:
            rn = normalize_name(r["name"])
            if rn and (rn in norm_name or norm_name in rn) and abs(len(rn) - len(norm_name)) < 8:
                return r["id"]
    return best_id


def get_other_operator_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM operators WHERE slug = 'other'").fetchone()
    return row["id"] if row else 20


def upsert_from_pwc(conn: sqlite3.Connection, feat: dict, other_op_id: int) -> str:
    a = feat.get("attributes", {})
    g = feat.get("geometry", {})
    lat, lng = g.get("y"), g.get("x")
    if lat is None or lng is None:
        return "skip_no_geom"

    name = (a.get("BuildingName") or a.get("PlanningCaseName")
            or a.get("PermitCase") or f"PWC Data Center {a.get('OBJECTID')}")
    address = a.get("Address")
    object_id = str(a.get("OBJECTID"))

    enrich_fields = {
        "is_inventory_only": 1,
        "arcgis_source": "PWC",
        "arcgis_object_id": object_id,
        "building_status": a.get("BuildingStatus"),
        "permit_status": a.get("PermitStatus"),
        "planned_gfa": a.get("GFA"),
        "approved_gfa": a.get("ApprovedGFA"),
        "permitted_gfa": a.get("PermittedGFA"),
        "rea_taxed_gfa": a.get("REATaxedGFA"),
        "gpin_parcel": a.get("GPIN"),
        "energov_case": a.get("EnergovID"),
        "planning_case": a.get("PlanningCaseNumber"),
    }
    if a.get("LastEditDate"):
        try:
            enrich_fields["arcgis_update_date"] = (
                __import__("datetime").datetime.fromtimestamp(a["LastEditDate"] / 1000.0).date().isoformat()
            )
        except Exception:
            pass

    fid = find_existing_match(conn, lat=lat, lng=lng, name=name, address=address)
    if fid is not None:
        del enrich_fields["is_inventory_only"]  # keep existing analyzed flag
        set_clause = ", ".join(f"{k} = ?" for k, v in enrich_fields.items() if v is not None)
        if set_clause:
            vals = [v for v in enrich_fields.values() if v is not None] + [fid]
            conn.execute(f"UPDATE facilities SET {set_clause} WHERE id = ?", vals)
        return "enriched"

    conn.execute(
        """INSERT INTO facilities (name, operator_id, county, state, lat, lng, address,
                                   mw_est, year_online, source_url,
                                   is_inventory_only, arcgis_source, arcgis_object_id,
                                   building_status, permit_status, planned_gfa,
                                   approved_gfa, permitted_gfa, rea_taxed_gfa,
                                   gpin_parcel, energov_case, planning_case, arcgis_update_date)
           VALUES (?, ?, ?, 'VA', ?, ?, ?, NULL, ?, ?, 1, 'PWC', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            name, other_op_id, "Prince William", lat, lng, address,
            a.get("YearBuilt"), "https://gisweb.pwcva.gov/", object_id,
            a.get("BuildingStatus"), a.get("PermitStatus"),
            a.get("GFA"), a.get("ApprovedGFA"), a.get("PermittedGFA"), a.get("REATaxedGFA"),
            a.get("GPIN"), a.get("EnergovID"), a.get("PlanningCaseNumber"),
            enrich_fields.get("arcgis_update_date"),
        ),
    )
    return "inserted"


def upsert_from_pec(conn: sqlite3.Connection, feat: dict, other_op_id: int) -> str:
    a = feat.get("attributes", {})
    g = feat.get("geometry", {})
    lat, lng = g.get("y"), g.get("x")
    if lat is None or lng is None:
        return "skip_no_geom"
    name = a.get("Name") or f"PEC Data Center {a.get('OBJECTID')}"
    address = a.get("Address")
    juris = a.get("Juisdiction") or a.get("Jurisdiction")  # PEC mis-spelled the field
    county = (juris or "").replace(" County", "").strip() or "Unknown"
    object_id = str(a.get("OBJECTID"))

    update_date = None
    if a.get("Update_Date"):
        try:
            update_date = __import__("datetime").datetime.fromtimestamp(a["Update_Date"] / 1000.0).date().isoformat()
        except Exception:
            pass

    fid = find_existing_match(conn, lat=lat, lng=lng, name=name, address=address)
    if fid is not None:
        # Only fill empty fields; never overwrite an already-PEC or PWC source.
        conn.execute(
            """UPDATE facilities SET
                 operational_status = COALESCE(operational_status, ?),
                 pec_jurisdiction = COALESCE(pec_jurisdiction, ?),
                 arcgis_update_date = COALESCE(arcgis_update_date, ?)
               WHERE id = ?""",
            (a.get("Status"), juris, update_date, fid),
        )
        return "enriched"

    conn.execute(
        """INSERT INTO facilities (name, operator_id, county, state, lat, lng, address,
                                   source_url, is_inventory_only, arcgis_source, arcgis_object_id,
                                   operational_status, pec_jurisdiction, arcgis_update_date)
           VALUES (?, ?, ?, 'VA', ?, ?, ?, ?, 1, 'PEC', ?, ?, ?, ?)""",
        (
            name, other_op_id, county, lat, lng, address,
            "https://pec-geohub-piedmont.hub.arcgis.com/datasets/virginia-data-centers",
            object_id, a.get("Status"), juris, update_date,
        ),
    )
    return "inserted"


def upsert_from_loudoun(conn: sqlite3.Connection, feat: dict, other_op_id: int) -> str:
    a = feat.get("attributes", {})
    g = feat.get("geometry", {})
    lat = a.get("Latitude") or (g.get("y") if g else None)
    lng = a.get("Longitude") or (g.get("x") if g else None)
    if lat is None or lng is None:
        return "skip_no_geom"
    name = a.get("Site_Name") or f"Loudoun DC {a.get('Registration_No')}"
    address = a.get("Physical_Address_1")
    if a.get("Physical_Address_2"):
        address = f"{address}, {a.get('Physical_Address_2')}" if address else a.get("Physical_Address_2")
    object_id = str(a.get("OBJECTID"))

    fid = find_existing_match(conn, lat=lat, lng=lng, name=name, address=address)
    if fid is not None:
        conn.execute(
            """UPDATE facilities SET
                 operational_status = COALESCE(operational_status, ?),
                 arcgis_object_id = COALESCE(arcgis_object_id, ?),
                 arcgis_source = COALESCE(arcgis_source, ?)
               WHERE id = ?""",
            (a.get("Operational_Status"), object_id, "LOUDOUN", fid),
        )
        return "enriched"

    conn.execute(
        """INSERT INTO facilities (name, operator_id, county, state, lat, lng, address,
                                   source_url, is_inventory_only, arcgis_source, arcgis_object_id,
                                   operational_status)
           VALUES (?, ?, ?, 'VA', ?, ?, ?, ?, 1, 'LOUDOUN', ?, ?)""",
        (
            name, other_op_id, "Loudoun", lat, lng, address,
            "https://services2.arcgis.com/SbxFMy5nFd6wmwCw/",
            object_id, a.get("Operational_Status"),
        ),
    )
    return "inserted"


HANDLERS = {
    "PWC": upsert_from_pwc,
    "PEC": upsert_from_pec,
    "LOUDOUN": upsert_from_loudoun,
}


def run(only: list[str] | None = None) -> dict:
    stats: dict[str, dict[str, int]] = {}
    with get_conn() as conn:
        apply_migration(conn)
        other_op_id = get_other_operator_id(conn)
        for src in SOURCES:
            if only and src["key"] not in only:
                continue
            try:
                feats = fetch_source(src["key"], src["url"], src["params"])
            except Exception as e:
                log.exception("[%s] fetch failed: %s", src["key"], e)
                stats[src["key"]] = {"error": 1}
                continue
            handler = HANDLERS[src["key"]]
            counts = {"enriched": 0, "inserted": 0, "skip_no_geom": 0, "error": 0}
            for f in feats:
                try:
                    res = handler(conn, f, other_op_id)
                    counts[res] = counts.get(res, 0) + 1
                except Exception as e:
                    log.warning("[%s] row error: %s", src["key"], e)
                    counts["error"] += 1
            stats[src["key"]] = counts
            log.info("[%s] done: %s", src["key"], counts)
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="Comma-separated subset of PWC,PEC,LOUDOUN")
    args = ap.parse_args()
    only = [k.strip().upper() for k in args.only.split(",")] if args.only else None
    out = run(only=only)
    log.info("FINAL %s", json.dumps(out))
    if not out:
        sys.exit(1)
