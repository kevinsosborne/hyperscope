// API + SSE wrapper for Hyperscope backend

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

export type Facility = {
  id: number;
  name: string;
  county: string;
  state: string;
  lat: number;
  lng: number;
  mw_est: number | null;
  year_online: number | null;
  parent_campus: string | null;
  serving_utility: string | null;
  operator_name: string;
  operator_slug: string;
  color_hex: string;
  is_inventory_only?: number | null;
  arcgis_source?: string | null;
  operational_status?: string | null;
  building_status?: string | null;
  permit_status?: string | null;
};

export type Concern = {
  id: number;
  quote: string;
  speaker: string | null;
  timestamp_start: number | null;
  category: string;
  sentiment: number | null;
  meeting_title: string | null;
  meeting_date: string | null;
  youtube_url: string | null;
};

export type Mitigation = {
  id: number;
  text: string;
  category: string;
  committer: string;
  source_type: string;
  source_url: string | null;
  source_date: string | null;
  verifiability: string;
};

export type NewsArticle = {
  id: number;
  facility_id: number | null;
  county: string | null;
  title: string;
  source: string | null;
  url: string;
  published_date: string | null;
  snippet: string | null;
  fetched_at: string;
};

export type RegulatoryBlock = {
  scc_dockets: {
    operator_search: string | null;
    county_search: string | null;
    known_cases: { docket: string; title: string; url: string }[];
  };
  deq_permits: string | null;
  jlarc_report: { title: string; url: string; note: string };
  epa_egrid: { title: string; url: string; note: string };
};

export type FacilityDetail = Facility & {
  address: string | null;
  concerns: Concern[];
  mitigations: Mitigation[];
  news?: NewsArticle[];
  regulatory?: RegulatoryBlock;
  score?: {
    community_concerns_score: number;
    mitigations_score: number;
    best_practices_score: number;
    transparency_score: number;
    total_score: number;
    letter_grade: string;
    brief_text: string | null;
    axis_rationale?: Record<string, { score: number; rationale: string }>;
  };
};

export type PipelineEvent = {
  job_id: string;
  node: string;
  status: "started" | "progress" | "complete" | "failed";
  message: string;
  payload: Record<string, unknown> | null;
  timestamp: number;
};

export async function fetchAtlas(filters?: {
  operator?: string;
  county?: string;
  year_max?: number;
}): Promise<Facility[]> {
  const q = new URLSearchParams();
  if (filters?.operator) q.set("operator", filters.operator);
  if (filters?.county) q.set("county", filters.county);
  if (filters?.year_max) q.set("year_max", String(filters.year_max));
  const url = `${BASE}/atlas${q.toString() ? `?${q.toString()}` : ""}`;
  const r = await fetch(url);
  if (!r.ok) throw new Error(`Atlas fetch failed: ${r.status}`);
  const data = await r.json();
  return data.facilities as Facility[];
}

export async function fetchFacility(id: number): Promise<FacilityDetail> {
  const r = await fetch(`${BASE}/facility/${id}`);
  if (!r.ok) throw new Error(`Facility fetch failed: ${r.status}`);
  return (await r.json()) as FacilityDetail;
}

export async function triggerPipeline(
  type: "facility" | "operator" | "suitability" | "chat",
  args: Record<string, unknown>,
  options?: { live?: boolean }
): Promise<{ job_id: string; stream_url: string; cached?: boolean }> {
  const qs = options?.live ? "?live=1" : "";
  const r = await fetch(`${BASE}/pipeline/run/${type}${qs}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(args),
  });
  if (!r.ok) throw new Error(`Pipeline trigger failed: ${r.status}`);
  return r.json();
}

export function subscribePipeline(
  jobId: string,
  onEvent: (ev: PipelineEvent) => void,
  onEnd?: () => void,
): EventSource {
  const src = new EventSource(`${BASE}/pipeline/stream/${jobId}`);
  src.addEventListener("node", (e: MessageEvent) => {
    try {
      onEvent(JSON.parse(e.data) as PipelineEvent);
    } catch (err) {
      console.error("SSE parse error", err);
    }
  });
  src.addEventListener("end", () => {
    src.close();
    onEnd?.();
  });
  src.onerror = (e) => {
    console.warn("SSE error", e);
  };
  return src;
}
