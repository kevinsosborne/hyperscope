"use client";
import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, DollarSign, Building2, Activity, Users, Vote, ExternalLink, Quote as QuoteIcon, ShieldCheck, AlertTriangle, Newspaper } from "lucide-react";
import { cn, formatMW, categoryColor, categoryLabel } from "@/lib/utils";
import OrdinanceCard, { type Ordinances } from "@/components/OrdinanceCard";
import ProvenanceBadge from "@/components/ProvenanceBadge";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type CountyDetail = {
  name: string;
  slug: string;
  n_facilities: number;
  approx_mw: number;
  tax_revenue_recent_annual_usd: number;
  tax_revenue_year: number;
  tax_share_of_county_revenue_pct: number;
  active_policy_stance: string;
  key_supervisors: { name: string; district: string; stance: string }[];
  summary: string;
  wiki: string;
  deep_research?: {
    text: string;
    citations: { title: string | null; uri: string | null }[];
    model: string;
  };
  ordinances?: Ordinances;
  facilities: {
    id: number; name: string; mw_est: number | null;
    year_online: number | null; operator_name: string;
    operator_slug: string; color_hex: string;
    total_score: number | null; letter_grade: string | null;
    n_concerns: number;
  }[];
  concerns_by_category: { category: string; n: number }[];
  top_concerns_verbatim?: {
    id: number;
    quote: string;
    speaker: string | null;
    category: string;
    timestamp_start: number | null;
    facility_id: number;
    facility_name: string;
    operator_name: string | null;
    color_hex: string | null;
    meeting_title: string | null;
    meeting_date: string | null;
    youtube_url: string | null;
  }[];
  commitments?: {
    id: number;
    text: string;
    category: string;
    committer: string;
    source_type: string;
    source_url: string | null;
    source_date: string | null;
    verifiability: string;
    facility_id: number;
    facility_name: string;
    operator_name: string | null;
    color_hex: string | null;
  }[];
};

const STANCE_COLOR: Record<string, string> = {
  tightening: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  contested: "bg-red-500/20 text-red-300 border-red-500/40",
  regulating: "bg-blue-500/20 text-blue-300 border-blue-500/40",
  supportive: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
  opposition: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  developing: "bg-zinc-500/20 text-zinc-300 border-zinc-500/40",
  monitoring: "bg-zinc-500/20 text-zinc-300 border-zinc-500/40",
};

const fmtUSD = (n: number) => n >= 1e9 ? `$${(n/1e9).toFixed(1)}B` : n >= 1e6 ? `$${(n/1e6).toFixed(0)}M` : n > 0 ? `$${n.toLocaleString()}` : "$0";

type NewsArticle = {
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

export default function CountyPage() {
  const params = useParams();
  const slug = params.slug as string;
  const [d, setD] = useState<CountyDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [news, setNews] = useState<NewsArticle[]>([]);

  useEffect(() => {
    fetch(`${BASE}/county/${slug}`)
      .then(r => r.json()).then(setD).catch(console.error).finally(() => setLoading(false));
    fetch(`${BASE}/county/${slug}/news`)
      .then(r => r.ok ? r.json() : { articles: [] })
      .then((j: { articles?: NewsArticle[] }) => setNews(j.articles ?? []))
      .catch(() => setNews([]));
  }, [slug]);

  if (loading) return <div className="min-h-screen bg-zinc-950 text-white p-6">Loading…</div>;
  if (!d) return <div className="min-h-screen bg-zinc-950 text-white p-6">County not found.</div>;

  const maxConcernN = d.concerns_by_category.length > 0 ? Math.max(...d.concerns_by_category.map(c => c.n)) : 1;

  return (
    <main className="min-h-screen bg-zinc-950 text-white p-6">
      <header className="mb-6">
        <Link href="/counties" className="text-zinc-400 hover:text-white text-sm inline-flex items-center gap-1">
          <ArrowLeft size={14} /> All counties
        </Link>
        <div className="flex items-baseline justify-between mt-2">
          <div>
            <h1 className="text-3xl font-black">{d.name} County, Virginia</h1>
            <p className="text-zinc-400 text-sm mt-1">{d.n_facilities} facilities · {formatMW(d.approx_mw)}</p>
          </div>
          <span className={cn("text-xs font-bold uppercase px-3 py-1 rounded border", STANCE_COLOR[d.active_policy_stance] || STANCE_COLOR.developing)}>
            {d.active_policy_stance}
          </span>
        </div>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-5">
          <OrdinanceCard ordinances={d.ordinances} countyName={d.name} />

          <section className="border border-zinc-800 rounded-lg p-5 bg-zinc-900/40">
            <div className="text-xs uppercase tracking-wider text-zinc-500 mb-3">
              County Wiki — economic + political context
            </div>
            <div className="prose prose-invert prose-sm max-w-none">
              {d.wiki.split("\n\n").map((p, i) => (
                <p key={i} className="text-zinc-200 leading-relaxed mb-3 last:mb-0">{p}</p>
              ))}
            </div>
          </section>

          {d.deep_research && (
            <section className="border border-orange-500/30 rounded-lg p-5 bg-orange-500/5">
              <div className="flex items-baseline justify-between mb-3">
                <div className="text-xs uppercase tracking-wider text-orange-300">
                  Deep Research — Gemini 2.5 Pro + Google Search
                </div>
                <div className="text-[10px] text-zinc-500 font-mono">
                  {d.deep_research.citations.length} sources
                </div>
              </div>
              <div className="prose prose-invert prose-sm max-w-none">
                {d.deep_research.text.split(/\n(?=## )/).map((section, i) => {
                  const [head, ...rest] = section.split("\n");
                  const isHeading = head.startsWith("## ");
                  return (
                    <div key={i} className="mb-4 last:mb-0">
                      {isHeading && (
                        <h3 className="text-sm font-bold text-orange-300 mt-3 mb-1">
                          {head.replace(/^##\s+/, "")}
                        </h3>
                      )}
                      <p className="text-zinc-200 leading-relaxed text-sm whitespace-pre-line">
                        {isHeading ? rest.join("\n") : section}
                      </p>
                    </div>
                  );
                })}
              </div>
              {d.deep_research.citations.length > 0 && (
                <details className="mt-4 pt-3 border-t border-zinc-800">
                  <summary className="text-xs text-zinc-500 cursor-pointer hover:text-orange-400">
                    Show {d.deep_research.citations.length} citation sources
                  </summary>
                  <div className="mt-2 space-y-1 text-xs">
                    {d.deep_research.citations.slice(0, 30).map((c, i) => (
                      c.uri ? (
                        <a key={i} href={c.uri} target="_blank" rel="noreferrer"
                           className="block text-zinc-400 hover:text-orange-400 truncate">
                          [{i + 1}] {c.title || c.uri}
                        </a>
                      ) : null
                    ))}
                  </div>
                </details>
              )}
            </section>
          )}

          {d.commitments && d.commitments.length > 0 && (
            <section className="border border-emerald-500/30 rounded-lg p-5 bg-emerald-500/5">
              <div className="flex items-baseline justify-between mb-3">
                <h2 className="text-lg font-bold flex items-center gap-2">
                  <ShieldCheck size={18} className="text-emerald-300" />
                  What operators have committed to {d.name}
                </h2>
                <div className="text-[10px] text-emerald-300 font-mono">
                  {d.commitments.length} documented commitments
                </div>
              </div>
              <p className="text-xs text-zinc-400 mb-3 leading-relaxed">
                Public commitments from data center operators — proffers, CUP conditions, BOS testimony — with source citations.
                These differ from industry-comp estimates; each line is tied to a verifiable public document.
              </p>
              <div className="space-y-2">
                {d.commitments.slice(0, 10).map((m) => (
                  <div key={m.id} className="border-l-2 border-emerald-500/40 pl-3 py-1 bg-zinc-950/40 rounded-r">
                    <div className="text-sm text-zinc-100 leading-relaxed">{m.text}</div>
                    <div className="flex items-center gap-1.5 mt-1 text-[11px] text-zinc-400 flex-wrap">
                      {m.color_hex && <span className="w-2 h-2 rounded-full" style={{ background: m.color_hex }} />}
                      <span className="text-zinc-300">{m.operator_name || "?"}</span>
                      <span>·</span>
                      <span className="text-zinc-500">{m.facility_name}</span>
                      <span>·</span>
                      <span className="text-zinc-500">{m.category}</span>
                      <span>·</span>
                      <span className="text-zinc-500">{m.committer} via {m.source_type}</span>
                      <ProvenanceBadge
                        kind={m.source_url ? "primary" : "ai"}
                        label={m.source_url ? `verified ${m.verifiability}` : "no source"}
                      />
                      {m.source_url && (
                        <a href={m.source_url} target="_blank" rel="noreferrer"
                           className="text-emerald-400 hover:underline inline-flex items-center gap-0.5">
                          source <ExternalLink size={9} />
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {d.top_concerns_verbatim && d.top_concerns_verbatim.length > 0 && (
            <section className="border border-orange-500/30 rounded-lg p-5 bg-orange-500/5">
              <div className="flex items-baseline justify-between mb-3">
                <h2 className="text-lg font-bold flex items-center gap-2">
                  <AlertTriangle size={18} className="text-orange-300" />
                  What citizens are saying in {d.name}
                </h2>
                <div className="text-[10px] text-orange-300 font-mono">
                  top {d.top_concerns_verbatim.length} verbatim quotes
                </div>
              </div>
              <p className="text-xs text-zinc-400 mb-3 leading-relaxed">
                Real quotes extracted from public meeting transcripts. Each link opens the YouTube video at the timestamp of the speaker.
              </p>
              <div className="space-y-2">
                {d.top_concerns_verbatim.map((c) => (
                  <div key={c.id} className="border border-zinc-800 rounded p-3 bg-zinc-900/60">
                    <div className="flex items-start gap-2">
                      <QuoteIcon size={14} className="text-zinc-500 mt-1 flex-shrink-0" />
                      <div className="flex-1">
                        <div className="flex items-center gap-1.5 mb-1 flex-wrap">
                          <span
                            className="inline-block text-[10px] font-bold uppercase px-1.5 py-0.5 rounded"
                            style={{ background: categoryColor(c.category), color: "white" }}
                          >
                            {categoryLabel(c.category)}
                          </span>
                          <ProvenanceBadge
                            kind={c.youtube_url ? "primary" : "ai"}
                            label={c.youtube_url ? "verified" : "no source"}
                          />
                        </div>
                        <p className="text-sm text-zinc-100 italic leading-relaxed">&ldquo;{c.quote}&rdquo;</p>
                        <div className="text-[11px] text-zinc-500 mt-1.5">
                          — {c.speaker || "Unknown speaker"}
                          {c.meeting_title && <>, {c.meeting_title}{c.meeting_date && ` (${c.meeting_date})`}</>}
                        </div>
                        <div className="flex items-center gap-2 mt-1 text-[11px]">
                          <Link href={`/?facility=${c.facility_id}`} className="text-zinc-400 hover:text-orange-400 inline-flex items-center gap-1">
                            {c.color_hex && <span className="w-1.5 h-1.5 rounded-full" style={{ background: c.color_hex }} />}
                            {c.facility_name}
                          </Link>
                          {c.youtube_url && c.timestamp_start !== null && (
                            <a
                              href={`${c.youtube_url}&t=${c.timestamp_start}s`}
                              target="_blank"
                              rel="noreferrer"
                              className="text-orange-400 hover:underline inline-flex items-center gap-1"
                            >
                              ▶ {Math.floor((c.timestamp_start || 0) / 60)}:{String((c.timestamp_start || 0) % 60).padStart(2, "0")}
                            </a>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          <section className="border border-zinc-800 rounded-lg p-5 bg-zinc-900/40">
            <div className="flex items-baseline justify-between mb-3">
              <h2 className="text-lg font-bold flex items-center gap-2">
                <Newspaper size={18} className="text-zinc-300" />
                News coverage of {d.name}
              </h2>
              <div className="text-[10px] text-zinc-500 font-mono">
                {news.length > 0 ? `${news.length} articles` : "—"}
              </div>
            </div>
            {news.length === 0 ? (
              <div className="text-sm text-zinc-500">
                No news articles cached for this county yet.
              </div>
            ) : (
              <div className="space-y-2">
                {news.map((n) => (
                  <a
                    key={n.id}
                    href={n.url}
                    target="_blank"
                    rel="noreferrer"
                    className="block border border-zinc-800 hover:border-orange-500/40 rounded p-3 bg-zinc-950/40 transition-colors group"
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
                          {n.source && (
                            <span className="text-[11px] text-zinc-400">{n.source}</span>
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
                      </div>
                    </div>
                  </a>
                ))}
              </div>
            )}
          </section>

          <section>
            <h2 className="text-lg font-bold mb-3 flex items-center gap-2">
              <Building2 size={18} /> Facilities in {d.name}
            </h2>
            <div className="border border-zinc-800 rounded-lg overflow-hidden">
              <table className="w-full text-sm">
                <thead className="bg-zinc-900 text-xs uppercase text-zinc-500">
                  <tr>
                    <th className="text-left px-3 py-2">Name</th>
                    <th className="text-left px-3 py-2">Operator</th>
                    <th className="text-right px-3 py-2">MW</th>
                    <th className="text-right px-3 py-2">Year</th>
                    <th className="text-right px-3 py-2">Concerns</th>
                  </tr>
                </thead>
                <tbody>
                  {d.facilities.slice(0, 25).map(f => (
                    <tr key={f.id} className="border-t border-zinc-900 hover:bg-zinc-900/50">
                      <td className="px-3 py-2">
                        <Link href={`/?facility=${f.id}`} className="text-white hover:text-orange-400 inline-flex items-center gap-1">
                          {f.name}
                          <ExternalLink size={11} className="text-zinc-500" />
                        </Link>
                      </td>
                      <td className="px-3 py-2">
                        <Link href={`/operator/${f.operator_slug}`} className="text-zinc-300 hover:text-orange-400 inline-flex items-center gap-1">
                          <span className="w-2 h-2 rounded-full" style={{ background: f.color_hex }} />
                          {f.operator_name}
                        </Link>
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">{f.mw_est?.toFixed(0) ?? "—"}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-zinc-400">{f.year_online ?? "—"}</td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {f.n_concerns > 0 ? (
                          <span className="text-orange-400 font-semibold">{f.n_concerns}</span>
                        ) : <span className="text-zinc-600">—</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {d.facilities.length > 25 && (
              <div className="text-xs text-zinc-500 mt-2">+{d.facilities.length - 25} more (showing top 25)</div>
            )}
          </section>
        </div>

        <div className="space-y-4">
          <div className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
            <div className="text-xs uppercase tracking-wider text-zinc-500 mb-3">
              Data Center Tax Revenue (FY{d.tax_revenue_year})
            </div>
            <div className="text-4xl font-black text-emerald-400 mb-1">
              {fmtUSD(d.tax_revenue_recent_annual_usd)}<span className="text-zinc-500 text-sm font-semibold ml-1">/year</span>
            </div>
            {d.tax_share_of_county_revenue_pct > 0 && (
              <div className="mt-2">
                <div className="text-xs text-zinc-400 mb-1">% of county general fund</div>
                <div className="w-full bg-zinc-800 rounded-full h-3 overflow-hidden">
                  <div
                    className="bg-emerald-500 h-3 rounded-full transition-all"
                    style={{ width: `${Math.min(d.tax_share_of_county_revenue_pct, 100)}%` }}
                  />
                </div>
                <div className="text-xs text-emerald-300 mt-1 font-mono tabular-nums">
                  {d.tax_share_of_county_revenue_pct}%
                </div>
              </div>
            )}
          </div>

          {d.concerns_by_category.length > 0 && (
            <div className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
              <div className="text-xs uppercase tracking-wider text-zinc-500 mb-3">
                Recorded Concerns by Category
              </div>
              <div className="space-y-2">
                {d.concerns_by_category.map(c => (
                  <div key={c.category} className="flex items-center gap-2">
                    <div className="text-xs text-zinc-300 w-24">{categoryLabel(c.category)}</div>
                    <div className="flex-1 bg-zinc-800 rounded-full h-2 overflow-hidden">
                      <div
                        className="h-2 rounded-full"
                        style={{ width: `${(c.n / maxConcernN) * 100}%`, background: categoryColor(c.category) }}
                      />
                    </div>
                    <div className="text-xs text-zinc-300 font-mono w-8 text-right">{c.n}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {d.key_supervisors.length > 0 && (
            <div className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
              <div className="text-xs uppercase tracking-wider text-zinc-500 mb-3 inline-flex items-center gap-1">
                <Vote size={11} /> Key Supervisors
              </div>
              <div className="space-y-2">
                {d.key_supervisors.map(s => (
                  <div key={s.name} className="border-l-2 border-zinc-700 pl-3">
                    <div className="text-sm font-semibold text-white">{s.name}</div>
                    <div className="text-xs text-zinc-400">{s.district} · <span className="text-orange-300">{s.stance}</span></div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="border border-zinc-800 rounded-lg p-4 bg-orange-500/5">
            <div className="text-xs uppercase tracking-wider text-orange-300 mb-2 inline-flex items-center gap-1">
              <Users size={11} /> Civic Engagement
            </div>
            <p className="text-xs text-zinc-300 leading-relaxed">
              The wiki section above identifies the active public hearings, comment periods, and
              advocacy organizations where residents can engage. Click any facility for the full
              concern record + YouTube deep-links to the actual public meetings.
            </p>
          </div>
        </div>
      </div>
    </main>
  );
}
