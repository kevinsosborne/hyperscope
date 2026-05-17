"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  APIProvider,
  Map as GoogleMap,
  AdvancedMarker,
  useMap,
} from "@vis.gl/react-google-maps";
import { useHyperscope } from "@/lib/store";
import type { Facility } from "@/lib/api";

function countyNameToSlug(name: string): string {
  return name.toLowerCase().replace(/\s+/g, "-");
}

const KEY = process.env.NEXT_PUBLIC_GOOGLE_MAPS_KEY || "";
const MAP_ID = process.env.NEXT_PUBLIC_GOOGLE_MAP_ID || "hyperscope-dark";

export default function Map({ facilities }: { facilities: Facility[] }) {
  if (!KEY) {
    return (
      <div className="absolute inset-0 grid place-items-center bg-zinc-900 text-zinc-400">
        <div className="text-center p-6">
          <p className="text-sm">NEXT_PUBLIC_GOOGLE_MAPS_KEY missing.</p>
          <p className="text-xs mt-1">Get one at <a className="underline text-orange-400" href="https://console.cloud.google.com/google/maps-apis/credentials" target="_blank" rel="noreferrer">console.cloud.google.com/google/maps-apis/credentials</a></p>
        </div>
      </div>
    );
  }
  return (
    <APIProvider apiKey={KEY} libraries={["marker"]}>
      <div className="absolute inset-0">
        <GoogleMap
          mapId={MAP_ID}
          defaultCenter={{ lat: 38.2, lng: -78.5 }}
          defaultZoom={7}
          gestureHandling="greedy"
          disableDefaultUI={false}
          colorScheme="DARK"
          className="w-full h-full"
        >
          <MarkerLayer facilities={facilities} />
        </GoogleMap>
      </div>
    </APIProvider>
  );
}

function MarkerLayer({ facilities }: { facilities: Facility[] }) {
  const map = useMap();
  const router = useRouter();
  const year = useHyperscope((s) => s.year);
  const setSelected = useHyperscope((s) => s.setSelectedFacilityId);
  const operatorFilter = useHyperscope((s) => s.operatorFilter);
  const countyFilter = useHyperscope((s) => s.countyFilter);
  const [hoveredId, setHoveredId] = useState<number | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<string | null>(null);
  const [facilitiesByCategory, setFacilitiesByCategory] = useState<Set<number>>(new Set());
  const [hotFacilities, setHotFacilities] = useState<Set<number>>(new Set());
  const [showInventory, setShowInventory] = useState(true);
  const [showCounties, setShowCounties] = useState(true);
  const [showCables, setShowCables] = useState(true);
  const [showTransmission, setShowTransmission] = useState(false);
  const [enrichedCounties, setEnrichedCounties] = useState<Set<string>>(new Set());

  // Counties with at least one facility online AT OR BEFORE the current year.
  // Recomputed every render so polygon highlight tracks the year-slider.
  const facilityCounties = new Set(
    facilities
      .filter((f) => !f.year_online || f.year_online <= year)
      .map((f) => countyNameToSlug(f.county || ""))
  );

  // Fetch the list of counties we have curated data for so we can highlight
  // them differently from the 100+ VA counties we don't have any record on.
  useEffect(() => {
    const base = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";
    fetch(`${base}/atlas/counties`)
      .then((r) => r.json())
      .then((d: { counties: { slug: string }[] }) => {
        setEnrichedCounties(new Set(d.counties.map((c) => c.slug)));
      })
      .catch(() => setEnrichedCounties(new Set()));
  }, []);

  // Load + render VA county boundaries via google.maps.Data layer.
  useEffect(() => {
    if (!map) return;
    if (!showCounties) {
      map.data.forEach((f) => map.data.remove(f));
      return;
    }
    let cancelled = false;
    fetch("/va-counties.geojson")
      .then((r) => r.json())
      .then((geojson) => {
        if (cancelled) return;
        map.data.forEach((f) => map.data.remove(f));
        map.data.addGeoJson(geojson);
        map.data.setStyle((feature) => {
          const rawName = (feature.getProperty("NAME") as string) || "";
          const slug = countyNameToSlug(rawName);
          const hasFacility = facilityCounties.has(slug);
          if (hasFacility) {
            return {
              fillColor: "#FF6B35",
              fillOpacity: 0.14,
              strokeColor: "#FF6B35",
              strokeOpacity: 0.9,
              strokeWeight: 1.4,
              clickable: true,
            };
          }
          return {
            fillColor: "#52525b",
            fillOpacity: 0.02,
            strokeColor: "#71717a",
            strokeOpacity: 0.25,
            strokeWeight: 0.4,
            clickable: true,
          };
        });
        map.data.addListener("mouseover", (e: google.maps.Data.MouseEvent) => {
          map.data.overrideStyle(e.feature, {
            fillOpacity: 0.20,
            strokeOpacity: 1.0,
            strokeWeight: 2,
          });
        });
        map.data.addListener("mouseout", (e: google.maps.Data.MouseEvent) => {
          map.data.revertStyle(e.feature);
        });
        map.data.addListener("click", (e: google.maps.Data.MouseEvent) => {
          const rawName = (e.feature.getProperty("NAME") as string) || "";
          const slug = countyNameToSlug(rawName);
          if (enrichedCounties.has(slug)) {
            router.push(`/county/${slug}`);
          } else if (facilityCounties.has(slug)) {
            // County has facilities but no wiki yet — set countyFilter so the
            // map filters to that county; user can still click a facility marker.
            useHyperscope.getState().setCountyFilter(rawName);
          }
        });
      });
    return () => {
      cancelled = true;
      map.data.forEach((f) => map.data.remove(f));
    };
  }, [map, showCounties, enrichedCounties, facilities.length, year, router]);

  // Submarine cable polylines. Rendered on a separate google.maps.Polyline list
  // so they don't interfere w/ the county Data layer above. Toggle from legend.
  useEffect(() => {
    if (!map) return;
    const drawn: google.maps.Polyline[] = [];
    const infos: google.maps.InfoWindow[] = [];
    if (!showCables) return;
    let cancelled = false;
    fetch("/va-cables.geojson")
      .then((r) => r.json())
      .then((gj: { features: { geometry: { type: string; coordinates: unknown }; properties: Record<string, unknown> }[] }) => {
        if (cancelled || !map) return;
        const NAME_TO_COLOR: Record<string, string> = {
          MAREA: "#22d3ee",
          BRUSA: "#a78bfa",
          Dunant: "#34d399",
          "Confluence-1": "#fbbf24",
        };
        for (const f of gj.features) {
          const name = (f.properties.name as string) || "";
          const color = NAME_TO_COLOR[name] || "#94a3b8";
          const geom = f.geometry;
          const segments: number[][][] = geom.type === "MultiLineString"
            ? (geom.coordinates as number[][][])
            : geom.type === "LineString"
              ? [geom.coordinates as number[][]]
              : [];
          const meta = f.properties as Record<string, string | number | undefined>;
          for (const seg of segments) {
            const path = seg.map(([lng, lat]) => ({ lat: lat as number, lng: lng as number }));
            const line = new google.maps.Polyline({
              path,
              geodesic: false,
              strokeColor: color,
              strokeOpacity: 0.85,
              strokeWeight: 2,
              map,
            });
            const info = new google.maps.InfoWindow({
              content: `<div style="color:#000;font-size:12px;font-family:system-ui;max-width:260px">
                <strong>${name}</strong><br/>
                ${meta.route ? `<div style="margin-top:4px">${meta.route}</div>` : ""}
                ${meta.capacity ? `<div>Capacity: ${meta.capacity}</div>` : ""}
                ${meta.rfs ? `<div>Ready for service: ${meta.rfs}</div>` : ""}
                ${meta.owners ? `<div>Owners: ${meta.owners}</div>` : ""}
                <div style="margin-top:4px"><a target="_blank" href="https://www.submarinecablemap.com/cable/${(name||"").toLowerCase()}">TeleGeography ↗</a></div>
              </div>`,
            });
            line.addListener("click", (e: google.maps.MapMouseEvent) => {
              info.setPosition(e.latLng);
              info.open({ map });
            });
            drawn.push(line);
            infos.push(info);
          }
        }
      })
      .catch((e) => console.warn("cables fetch failed", e));
    return () => {
      cancelled = true;
      drawn.forEach((l) => l.setMap(null));
      infos.forEach((i) => i.close());
    };
  }, [map, showCables]);

  // Transmission proposals (PEC Albemarle-Charlottesville layer): PJM 2022/2024
  // window proposals + JFY corridors + Dooms/Charlottesville-Gordonsville lines.
  // Toggled off by default — it's a power-user layer for understanding what
  // grid build-out the data-center load is driving.
  useEffect(() => {
    if (!map) return;
    const drawn: google.maps.Polyline[] = [];
    const infos: google.maps.InfoWindow[] = [];
    if (!showTransmission) return;
    let cancelled = false;
    fetch("/va-transmission.geojson")
      .then((r) => r.json())
      .then((gj: { features: { geometry: { type: string; coordinates: unknown }; properties: Record<string, unknown> }[] }) => {
        if (cancelled || !map) return;
        for (const f of gj.features) {
          const props = f.properties || {};
          const layerName = (props._layer_name as string) || "Transmission proposal";
          const color = (props._layer_color as string) || "#A78BFA";
          const geom = f.geometry;
          const segments: number[][][] = geom.type === "MultiLineString"
            ? (geom.coordinates as number[][][])
            : geom.type === "LineString"
              ? [geom.coordinates as number[][]]
              : [];
          const summaryRows = Object.entries(props)
            .filter(([k]) => !k.startsWith("_") && !["OBJECTID", "Shape__Length", "Shape_Length"].includes(k))
            .slice(0, 8)
            .map(([k, v]) => `<div><strong>${k}:</strong> ${String(v).slice(0, 80)}</div>`)
            .join("");
          for (const seg of segments) {
            const path = seg.map(([lng, lat]) => ({ lat: lat as number, lng: lng as number }));
            const line = new google.maps.Polyline({
              path,
              geodesic: false,
              strokeColor: color,
              strokeOpacity: 0.85,
              strokeWeight: 3,
              map,
            });
            const info = new google.maps.InfoWindow({
              content: `<div style="color:#000;font-size:11px;font-family:system-ui;max-width:300px">
                <div style="font-weight:bold;color:#7c3aed;margin-bottom:6px">${layerName}</div>
                ${summaryRows}
                <div style="margin-top:6px"><a target="_blank" href="https://www.pecva.org/region/albemarle-charlottesville-region/initial-transmission-proposals-pec-web-map/">PEC source ↗</a></div>
              </div>`,
            });
            line.addListener("click", (e: google.maps.MapMouseEvent) => {
              info.setPosition(e.latLng);
              info.open({ map });
            });
            drawn.push(line);
            infos.push(info);
          }
        }
      })
      .catch((e) => console.warn("transmission fetch failed", e));
    return () => {
      cancelled = true;
      drawn.forEach((l) => l.setMap(null));
      infos.forEach((i) => i.close());
    };
  }, [map, showTransmission]);

  // Listen for ConcernCloud category filter events
  useEffect(() => {
    const handler = async (e: Event) => {
      const cat = (e as CustomEvent).detail?.category as string | null;
      setCategoryFilter(cat);
      if (!cat) {
        setFacilitiesByCategory(new Set());
        return;
      }
      const base = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";
      const r = await fetch(`${base}/atlas/query`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tool: "sql_query",
          args: { query: `SELECT DISTINCT facility_id FROM concerns WHERE category = '${cat}'` },
        }),
      });
      const d = await r.json();
      const ids = new Set<number>((d.result || []).map((r: { facility_id: number }) => r.facility_id));
      setFacilitiesByCategory(ids);
    };
    window.addEventListener("hyperscope-category-filter", handler);
    return () => window.removeEventListener("hyperscope-category-filter", handler);
  }, []);

  // Load hot facilities (>= 5 concerns) once on mount
  useEffect(() => {
    const base = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";
    fetch(`${base}/atlas/query`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tool: "sql_query",
        args: { query: "SELECT facility_id, COUNT(*) AS n FROM concerns GROUP BY facility_id HAVING n >= 5" },
      }),
    })
      .then((r) => r.json())
      .then((d) => {
        const ids = new Set<number>((d.result || []).map((r: { facility_id: number }) => r.facility_id));
        setHotFacilities(ids);
      });
  }, []);

  // Empty-land click handler intentionally removed — clicking arbitrary land
  // outside a county polygon should do nothing. County polygon clicks
  // (handled by the Data layer above) navigate to /county/{slug} when the
  // county has rich Hyperscope data.

  const filtered = facilities.filter((f) => {
    if (f.year_online && f.year_online > year) return false;
    if (operatorFilter && f.operator_slug !== operatorFilter) return false;
    if (countyFilter && f.county !== countyFilter) return false;
    if (categoryFilter && !facilitiesByCategory.has(f.id)) return false;
    if (f.is_inventory_only === 1 && !showInventory) return false;
    return true;
  });

  const analyzedCount = facilities.filter((f) => !f.is_inventory_only).length;
  const inventoryCount = facilities.filter((f) => f.is_inventory_only === 1).length;

  return (
    <>
      {filtered.map((f) => {
        if (f.is_inventory_only === 1) {
          return (
            <AdvancedMarker
              key={`inv-${f.id}`}
              position={{ lat: f.lat, lng: f.lng }}
              title={`${f.name} — ${f.county} County${f.operational_status ? ` · ${f.operational_status}` : ""} · inventory only (no Hyperscope analysis yet)`}
            >
              <div
                style={{
                  width: 6,
                  height: 6,
                  background: "rgba(255,255,255,0.85)",
                  border: "1px solid rgba(0,0,0,0.4)",
                  borderRadius: "50%",
                  boxShadow: "0 0 2px rgba(0,0,0,0.5)",
                  pointerEvents: "auto",
                  cursor: "default",
                }}
              />
            </AdvancedMarker>
          );
        }
        const size = Math.max(10, Math.min(38, Math.sqrt(f.mw_est || 25) * 2.2));
        const isHot = hotFacilities.has(f.id);
        return (
          <AdvancedMarker
            key={f.id}
            position={{ lat: f.lat, lng: f.lng }}
            onClick={(e) => {
              if ((e as unknown as { stop: () => void }).stop) {
                (e as unknown as { stop: () => void }).stop();
              }
              setSelected(f.id);
            }}
            title={`${f.name} — ${f.operator_name} (${f.mw_est ?? "?"} MW)${isHot ? " 🔥 contested" : ""}`}
          >
            <div
              onMouseEnter={() => setHoveredId(f.id)}
              onMouseLeave={() => setHoveredId(null)}
              style={{
                position: "relative",
                width: size,
                height: size,
                background: f.color_hex,
                border: isHot ? "2px solid #FF6B35" : "2px solid white",
                borderRadius: "50%",
                boxShadow: isHot ? "0 0 12px rgba(255, 107, 53, 0.7)" : "0 0 6px rgba(0,0,0,0.6)",
                cursor: "pointer",
                opacity: hoveredId === f.id ? 1 : 0.85,
                transform: hoveredId === f.id ? "scale(1.25)" : "scale(1)",
                transition: "transform 0.15s ease, opacity 0.15s ease",
              }}
            >
              {isHot && (
                <span
                  style={{
                    position: "absolute",
                    top: -8,
                    right: -8,
                    fontSize: "12px",
                    pointerEvents: "none",
                  }}
                >🔥</span>
              )}
            </div>
          </AdvancedMarker>
        );
      })}
      <div className="absolute bottom-4 left-5 z-30 bg-zinc-950/90 backdrop-blur-md border border-zinc-700 rounded-lg px-3 py-2 text-xs shadow-2xl space-y-1.5">
        <label className="flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={showCounties}
            onChange={(e) => setShowCounties(e.target.checked)}
            className="accent-orange-500"
          />
          <span className="text-zinc-200">VA county boundaries</span>
        </label>
        <label className="flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={showCables}
            onChange={(e) => setShowCables(e.target.checked)}
            className="accent-orange-500"
          />
          <span className="text-zinc-200">Submarine cables (zoom out)</span>
        </label>
        <label className="flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={showTransmission}
            onChange={(e) => setShowTransmission(e.target.checked)}
            className="accent-orange-500"
          />
          <span className="text-zinc-200">PEC transmission proposals (PJM)</span>
        </label>
        {inventoryCount > 0 && (
          <>
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={showInventory}
                onChange={(e) => setShowInventory(e.target.checked)}
                className="accent-orange-500"
              />
              <span className="text-zinc-200">Show {inventoryCount} inventory dots</span>
            </label>
            <div className="text-[10px] text-zinc-500">
              {analyzedCount} analyzed + {inventoryCount} PEC/PWC/Loudoun inventory
            </div>
          </>
        )}
        <div className="text-[10px] text-zinc-500 leading-tight pt-1 border-t border-zinc-800 space-y-0.5">
          <div className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm bg-orange-500/40 border border-orange-500" />
            <span>has data centers — tracks year slider</span>
          </div>
          <div className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm bg-zinc-700/40 border border-zinc-600" />
            <span>none</span>
          </div>
        </div>
      </div>
    </>
  );
}
