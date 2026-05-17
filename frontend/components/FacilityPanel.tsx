"use client";
import { useEffect, useState } from "react";
import { X, ExternalLink, Quote as QuoteIcon, CheckCircle2, Newspaper } from "lucide-react";
import * as Tabs from "@radix-ui/react-tabs";
import { fetchFacility, type FacilityDetail, type PipelineEvent } from "@/lib/api";
import { useHyperscope } from "@/lib/store";
import { categoryLabel, categoryColor, formatMW } from "@/lib/utils";
import PipelineGraph from "./PipelineGraph";
import BenefitsBlock from "./BenefitsBlock";
import OrdinanceCard, { type Ordinances } from "./OrdinanceCard";
import ProvenanceBadge from "./ProvenanceBadge";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type CountyData = {
  name: string;
  slug: string;
  approx_mw: number;
  tax_revenue_recent_annual_usd: number;
  ordinances?: Ordinances;
};

function countySlug(countyName: string): string {
  return countyName.toLowerCase().replace(/\s+/g, "-");
}

export default function FacilityPanel() {
  const id = useHyperscope((s) => s.selectedFacilityId);
  const setSelected = useHyperscope((s) => s.setSelectedFacilityId);
  const [data, setData] = useState<FacilityDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshedAt, setRefreshedAt] = useState<number | null>(null);
  const [refreshAgeSec, setRefreshAgeSec] = useState<number>(0);
  const [county, setCounty] = useState<CountyData | null>(null);

  useEffect(() => {
    if (id === null) {
      setData(null);
      setRefreshedAt(null);
      setCounty(null);
      return;
    }
    setLoading(true);
    fetchFacility(id)
      .then((d) => {
        setData(d);
        // fetch county once per selection so ordinance + benefits get county snapshot
        if (d?.county) {
          fetch(`${BASE}/county/${countySlug(d.county)}`)
            .then((r) => (r.ok ? r.json() : null))
            .then((c: CountyData | null) => setCounty(c))
            .catch(() => setCounty(null));
        }
      })
      .catch((e) => console.error(e))
      .finally(() => setLoading(false));
  }, [id]);

  // Tick a once-per-second ageing counter so the pill can show "8s ago" and
  // fade after 30 seconds without re-running other effects.
  useEffect(() => {
    if (refreshedAt === null) return;
    setRefreshAgeSec(0);
    const t = setInterval(() => {
      setRefreshAgeSec((s) => s + 1);
    }, 1000);
    return () => clearInterval(t);
  }, [refreshedAt]);

  if (id === null) return null;

  const handlePipelineComplete = (_events: PipelineEvent[]) => {
    fetchFacility(id).then((d) => {
      setData(d);
      setRefreshedAt(Date.now());
    });
  };

  const showRefreshPill = refreshedAt !== null && refreshAgeSec < 30;

  return (
    <aside className="absolute top-0 right-0 bottom-0 w-[480px] z-20 bg-zinc-950/95 backdrop-blur-md border-l border-zinc-800 shadow-2xl overflow-y-auto">
      <button
        onClick={() => setSelected(null)}
        className="absolute top-3 right-3 text-zinc-400 hover:text-white"
        aria-label="Close panel"
      >
        <X size={20} />
      </button>
      <div className="p-5 pt-12">
        {loading && <div className="text-zinc-400">Loading…</div>}
        {data && (
          <>
            <div className="mb-3">
              <div
                className="inline-block w-3 h-3 rounded-full mr-2 align-middle"
                style={{ background: data.color_hex }}
              />
              <span className="text-xs text-zinc-400 uppercase tracking-wider">{data.operator_name}</span>
            </div>
            <h2 className="text-2xl font-bold text-white mb-1">{data.name}</h2>
            <div className="text-sm text-zinc-400 mb-4">
              {data.county} County, {data.state} · {formatMW(data.mw_est)} · Online {data.year_online ?? "—"}
            </div>

            {data.score && (
              <div className="mb-5 grid grid-cols-2 gap-2 text-xs">
                <div className="border border-zinc-800 rounded p-2">
                  <div className="text-zinc-500">Total Score</div>
                  <div className="text-white text-lg font-bold">{data.score.total_score}/100 ({data.score.letter_grade})</div>
                </div>
                <div className="border border-zinc-800 rounded p-2 text-zinc-300">
                  <div className="text-zinc-500">Axes</div>
                  <div className="font-mono">{data.score.community_concerns_score} · {data.score.mitigations_score} · {data.score.best_practices_score} · {data.score.transparency_score}</div>
                </div>
              </div>
            )}

            <Tabs.Root defaultValue="overview" className="w-full">
              <Tabs.List className="flex border-b border-zinc-800 mb-3 overflow-x-auto">
                {["overview", "concerns", "best-practices", "news", "regulatory", "pipeline"].map((t) => (
                  <Tabs.Trigger
                    key={t}
                    value={t}
                    className="px-3 py-2 text-xs font-medium text-zinc-400 hover:text-white data-[state=active]:text-orange-400 data-[state=active]:border-b-2 data-[state=active]:border-orange-400 -mb-px whitespace-nowrap"
                  >
                    {t === "best-practices" ? "Best Practices" : t.charAt(0).toUpperCase() + t.slice(1)}
                  </Tabs.Trigger>
                ))}
              </Tabs.List>

              <Tabs.Content value="overview" className="space-y-2 text-sm text-zinc-300">
                <Row label="Operator" value={data.operator_name} />
                <Row label="County" value={data.county} />
                <Row label="State" value={data.state} />
                <Row label="MW" value={formatMW(data.mw_est)} />
                <Row label="Year Online" value={data.year_online ?? "—"} />
                {data.parent_campus && <Row label="Parent Campus" value={data.parent_campus} />}
                {data.serving_utility && <Row label="Serving Utility" value={data.serving_utility} />}
                {data.score?.brief_text && (
                  <div className="mt-4 p-3 bg-zinc-900 rounded border border-zinc-800">
                    <div className="flex items-center justify-between mb-2">
                      <div className="text-xs uppercase text-zinc-500">Executive Brief</div>
                      <ProvenanceBadge kind="ai" />
                    </div>
                    <p className="text-sm text-zinc-200 whitespace-pre-line">{data.score.brief_text}</p>
                  </div>
                )}
                <BenefitsBlock
                  facilityMw={data.mw_est}
                  countyName={data.county}
                  county={county}
                  mitigations={data.mitigations}
                />
              </Tabs.Content>

              <Tabs.Content value="concerns" className="space-y-2">
                {data.concerns.length === 0 ? (
                  <div className="text-zinc-500 text-sm">No concerns extracted yet. Run pipeline below.</div>
                ) : (
                  data.concerns.map((c) => (
                    <div key={c.id} className="border border-zinc-800 rounded p-3 bg-zinc-900/50">
                      <div className="flex items-start gap-2">
                        <QuoteIcon size={16} className="text-zinc-500 mt-0.5" />
                        <div className="flex-1">
                          <div className="flex items-center gap-1 mb-1 flex-wrap">
                            <div
                              className="inline-block text-[10px] font-bold uppercase px-1.5 py-0.5 rounded"
                              style={{ background: categoryColor(c.category), color: "white" }}
                            >
                              {categoryLabel(c.category)}
                            </div>
                            <ProvenanceBadge
                              kind={c.youtube_url ? "primary" : "ai"}
                              label={c.youtube_url ? "verified" : "no source"}
                            />
                          </div>
                          <p className="text-zinc-200 text-sm italic">&ldquo;{c.quote}&rdquo;</p>
                          <div className="text-xs text-zinc-500 mt-1">
                            — {c.speaker || "Unknown speaker"}
                            {c.meeting_title && (
                              <>, {c.meeting_title} ({c.meeting_date})</>
                            )}
                          </div>
                          {c.youtube_url && c.timestamp_start !== null && (
                            <a
                              href={`${c.youtube_url}&t=${c.timestamp_start}s`}
                              target="_blank"
                              rel="noreferrer"
                              className="text-xs text-orange-400 hover:underline mt-1 inline-flex items-center gap-1"
                            >
                              Open at {Math.floor((c.timestamp_start || 0) / 60)}:{String((c.timestamp_start || 0) % 60).padStart(2, "0")}
                              <ExternalLink size={10} />
                            </a>
                          )}
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </Tabs.Content>

              <Tabs.Content value="mitigations" className="space-y-2">
                {data.mitigations.length === 0 ? (
                  <div className="text-zinc-500 text-sm">No mitigations cached. Run pipeline below.</div>
                ) : (
                  data.mitigations.map((m) => (
                    <div key={m.id} className="border border-zinc-800 rounded p-3 bg-zinc-900/50">
                      <div className="text-sm text-zinc-200">{m.text}</div>
                      <div className="flex items-center gap-1 flex-wrap text-xs text-zinc-500 mt-1.5">
                        <span>{categoryLabel(m.category) || m.category}</span>
                        <span>·</span>
                        <span>{m.committer}</span>
                        <span>·</span>
                        <span>{m.source_type}</span>
                        <ProvenanceBadge
                          kind={m.source_url ? "primary" : "ai"}
                          label={m.source_url ? `verified ${m.verifiability}` : "no source"}
                        />
                        {m.source_url && (
                          <a href={m.source_url} target="_blank" rel="noreferrer"
                             className="text-orange-400 hover:underline inline-flex items-center gap-0.5">
                            source <ExternalLink size={10} />
                          </a>
                        )}
                      </div>
                    </div>
                  ))
                )}
              </Tabs.Content>

              <Tabs.Content value="best-practices" className="space-y-2">
                {data.score?.axis_rationale ? (
                  <>
                    {Object.entries(data.score.axis_rationale).filter(([k]) => !k.startsWith("_")).map(([axis, info]) => {
                      const axisInfo = info as { score: number; rationale: string; key_evidence?: string[]; retrieved_citations?: string[] };
                      return (
                        <div key={axis} className="border border-zinc-800 rounded p-3 bg-zinc-900/50">
                          <div className="flex justify-between items-baseline mb-1">
                            <div className="text-sm font-semibold text-white">{categoryLabel(axis)}</div>
                            <div className="flex items-center gap-1.5">
                              <ProvenanceBadge kind="rag" label="JLARC RAG" />
                              <div className="text-orange-400 font-mono">{axisInfo.score}/25</div>
                            </div>
                          </div>
                          <p className="text-sm text-zinc-300">{axisInfo.rationale}</p>
                        </div>
                      );
                    })}
                    {(data.score.axis_rationale as Record<string, unknown>)._citations && (
                      <div className="mt-4 border-t border-zinc-800 pt-3">
                        <div className="text-xs uppercase text-zinc-500 mb-2">
                          Vertex AI RAG Citations — JLARC 2024 Data Center Study
                        </div>
                        <div className="space-y-1.5">
                          {((data.score.axis_rationale as Record<string, unknown>)._citations as { document: string; page_number: number | null; chunk_preview: string }[]).slice(0, 5).map((c, i) => (
                            <div key={i} className="text-xs text-zinc-400 border-l-2 border-orange-500/40 pl-2">
                              <div className="text-orange-300 font-mono">
                                {c.document}{c.page_number !== null ? ` p.${c.page_number}` : ""}
                              </div>
                              <div className="italic text-zinc-500">&ldquo;{c.chunk_preview.slice(0, 200)}{c.chunk_preview.length > 200 ? "…" : ""}&rdquo;</div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </>
                ) : (
                  <div className="text-zinc-500 text-sm">No scores yet. Run pipeline.</div>
                )}
              </Tabs.Content>

              <Tabs.Content value="news" className="space-y-2">
                {(!data.news || data.news.length === 0) ? (
                  <div className="text-zinc-500 text-sm">
                    No news articles cached for this facility yet.
                  </div>
                ) : (
                  data.news.map((n) => (
                    <a
                      key={n.id}
                      href={n.url}
                      target="_blank"
                      rel="noreferrer"
                      className="block border border-zinc-800 hover:border-orange-500/40 rounded p-3 bg-zinc-900/50 transition-colors group"
                    >
                      <div className="flex items-start gap-2">
                        <Newspaper size={14} className="text-zinc-500 mt-1 flex-shrink-0" />
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-1.5 mb-1 flex-wrap">
                            <ProvenanceBadge kind="primary" label={n.source || "news source"} />
                            {n.published_date && (
                              <span className="text-[10px] text-zinc-500 font-mono">
                                {n.published_date}
                              </span>
                            )}
                          </div>
                          <div className="text-sm text-zinc-100 group-hover:text-orange-300 font-medium leading-snug">
                            {n.title}
                            <ExternalLink size={11} className="inline ml-1 text-zinc-500 group-hover:text-orange-400" />
                          </div>
                          {n.snippet && (
                            <p className="text-xs text-zinc-400 mt-1 leading-relaxed line-clamp-2">
                              {n.snippet}
                            </p>
                          )}
                          {n.source && (
                            <div className="text-[11px] text-zinc-500 mt-1">{n.source}</div>
                          )}
                        </div>
                      </div>
                    </a>
                  ))
                )}
              </Tabs.Content>

              <Tabs.Content value="regulatory" className="space-y-3 text-sm">
                {county?.ordinances && (
                  <OrdinanceCard ordinances={county.ordinances} countyName={data.county} compact />
                )}
                {data.regulatory ? (
                  <>
                    <div className="border border-zinc-800 rounded p-3 bg-zinc-900/50">
                      <div className="text-xs uppercase text-zinc-500 mb-2">VA State Corporation Commission Dockets</div>
                      {data.regulatory.scc_dockets.known_cases.map((c) => (
                        <div key={c.docket} className="mb-2 last:mb-0">
                          <a
                            href={c.url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-orange-400 hover:underline font-mono text-xs"
                          >
                            {c.docket}
                          </a>
                          <span className="text-zinc-300 ml-2">{c.title}</span>
                        </div>
                      ))}
                      {data.regulatory.scc_dockets.operator_search && (
                        <a
                          href={data.regulatory.scc_dockets.operator_search}
                          target="_blank"
                          rel="noreferrer"
                          className="text-xs text-orange-400 hover:underline mt-2 inline-block"
                        >
                          Search all SCC dockets mentioning {data.operator_name} →
                        </a>
                      )}
                    </div>

                    {data.regulatory.deq_permits && (
                      <div className="border border-zinc-800 rounded p-3 bg-zinc-900/50">
                        <div className="text-xs uppercase text-zinc-500 mb-1">VA DEQ Permits</div>
                        <a
                          href={data.regulatory.deq_permits}
                          target="_blank"
                          rel="noreferrer"
                          className="text-orange-400 hover:underline text-sm"
                        >
                          Look up active environmental permits for this site →
                        </a>
                      </div>
                    )}

                    <div className="border border-zinc-800 rounded p-3 bg-zinc-900/50">
                      <div className="text-xs uppercase text-zinc-500 mb-1">JLARC 2024 Study</div>
                      <a
                        href={data.regulatory.jlarc_report.url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-orange-400 hover:underline text-sm font-semibold"
                      >
                        {data.regulatory.jlarc_report.title} →
                      </a>
                      <p className="text-xs text-zinc-400 mt-1">{data.regulatory.jlarc_report.note}</p>
                    </div>

                    <div className="border border-zinc-800 rounded p-3 bg-zinc-900/50">
                      <div className="text-xs uppercase text-zinc-500 mb-1">EPA eGRID — Fuel Mix</div>
                      <a
                        href={data.regulatory.epa_egrid.url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-orange-400 hover:underline text-sm"
                      >
                        {data.regulatory.epa_egrid.title} →
                      </a>
                      <p className="text-xs text-zinc-400 mt-1">{data.regulatory.epa_egrid.note}</p>
                    </div>
                  </>
                ) : (
                  <div className="text-zinc-500">Loading regulatory data...</div>
                )}
              </Tabs.Content>

              <Tabs.Content value="pipeline" className="space-y-2">
                {showRefreshPill && (
                  <div
                    className={`inline-flex items-center gap-1.5 text-[11px] px-2 py-1 rounded transition-all duration-700 ${
                      refreshAgeSec < 8
                        ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                        : "bg-zinc-800 text-zinc-500 border border-zinc-700"
                    }`}
                  >
                    <CheckCircle2 size={12} />
                    Tabs refreshed {refreshAgeSec === 0 ? "just now" : `${refreshAgeSec}s ago`} from this run
                  </div>
                )}
                <PipelineGraph facilityId={id} onComplete={handlePipelineComplete} />
              </Tabs.Content>
            </Tabs.Root>
          </>
        )}
      </div>
    </aside>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex justify-between border-b border-zinc-900 py-1">
      <span className="text-zinc-500">{label}</span>
      <span className="text-zinc-200">{value}</span>
    </div>
  );
}
