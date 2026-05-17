"use client";
import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, ExternalLink, Building2 } from "lucide-react";
import {
  Radar, RadarChart, PolarGrid, PolarAngleAxis, PolarRadiusAxis, ResponsiveContainer,
} from "recharts";
import { cn, formatMW } from "@/lib/utils";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type OperatorFacility = {
  id: number;
  name: string;
  county: string;
  mw_est: number | null;
  year_online: number | null;
  parent_campus: string | null;
  serving_utility: string | null;
  total_score: number | null;
  letter_grade: string | null;
  n_concerns: number;
};

type OperatorDetail = {
  id: number;
  name: string;
  slug: string;
  color_hex: string;
  parent_company: string;
  is_hyperscaler: number;
  gni_total: number | null;
  community_concerns_weighted: number | null;
  mitigations_weighted: number | null;
  best_practices_weighted: number | null;
  transparency_weighted: number | null;
  tradeoffs_text: string | null;
  rank_rationale: string | null;
  n_facilities: number | null;
  total_mw: number | null;
  wiki_text: string | null;
  counties: string[];
  facilities: OperatorFacility[];
};

export default function OperatorPage() {
  const params = useParams();
  const slug = params.slug as string;
  const [data, setData] = useState<OperatorDetail | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch(`${BASE}/operator/${slug}`)
      .then((r) => r.json())
      .then(setData)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [slug]);

  if (loading) return <div className="min-h-screen bg-zinc-950 text-white p-6">Loading…</div>;
  if (!data) return <div className="min-h-screen bg-zinc-950 text-white p-6">Operator not found.</div>;

  const radarData = [
    { axis: "Concerns", value: data.community_concerns_weighted || 0 },
    { axis: "Mitigations", value: data.mitigations_weighted || 0 },
    { axis: "Best Practices", value: data.best_practices_weighted || 0 },
    { axis: "Transparency", value: data.transparency_weighted || 0 },
  ];

  return (
    <main className="min-h-screen bg-zinc-950 text-white p-6">
      <header className="mb-6 flex items-start justify-between gap-6">
        <div>
          <Link href="/operators" className="text-zinc-400 hover:text-white text-sm inline-flex items-center gap-1">
            <ArrowLeft size={14} /> All operators
          </Link>
          <div className="flex items-center gap-3 mt-2">
            <span className="w-4 h-4 rounded-full" style={{ background: data.color_hex }} />
            <h1 className="text-3xl font-black">{data.name}</h1>
            {data.is_hyperscaler ? (
              <span className="text-[10px] bg-orange-500 text-white px-2 py-0.5 rounded uppercase tracking-wider font-bold">Hyperscaler</span>
            ) : null}
          </div>
          <p className="text-zinc-400 text-sm mt-1">
            {data.parent_company !== "NA" && data.parent_company !== "Various"
              ? `Owned by ${data.parent_company} · `
              : ""}
            {data.n_facilities} facilities · {formatMW(data.total_mw)} · {data.counties.join(", ")}
          </p>
        </div>
        {data.gni_total !== null && (
          <div className="text-right">
            <div className="text-xs uppercase text-zinc-500 tracking-wider">Good Neighbor Index</div>
            <div className={cn(
              "text-5xl font-black tabular-nums",
              data.gni_total >= 70 ? "text-emerald-400" :
              data.gni_total >= 50 ? "text-amber-400" : "text-red-400",
            )}>{data.gni_total}<span className="text-zinc-600 text-2xl">/100</span></div>
          </div>
        )}
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          {data.wiki_text ? (
            <article className="border border-zinc-800 rounded-lg p-5 bg-zinc-900/40">
              <div className="text-xs uppercase tracking-wider text-zinc-500 mb-3">
                Operator Wiki — synthesized from public-record concerns + facility briefs
              </div>
              <div className="prose prose-invert prose-sm max-w-none">
                {data.wiki_text.split("\n\n").map((p, i) => (
                  <p key={i} className="text-zinc-200 leading-relaxed mb-3 last:mb-0">{p}</p>
                ))}
              </div>
            </article>
          ) : (
            <div className="border border-zinc-800 rounded-lg p-5 bg-zinc-900/40 text-zinc-500">
              Wiki entry not yet generated for this operator.
            </div>
          )}

          <section>
            <h2 className="text-lg font-bold mb-3 flex items-center gap-2">
              <Building2 size={18} /> Facilities ({data.facilities.length})
            </h2>
            <div className="border border-zinc-800 rounded-lg overflow-hidden">
              <table className="w-full text-sm">
                <thead className="bg-zinc-900 text-xs uppercase text-zinc-500">
                  <tr>
                    <th className="text-left px-3 py-2">Name</th>
                    <th className="text-left px-3 py-2">County</th>
                    <th className="text-right px-3 py-2">MW</th>
                    <th className="text-right px-3 py-2">Year</th>
                    <th className="text-right px-3 py-2">Score</th>
                    <th className="text-right px-3 py-2">Concerns</th>
                  </tr>
                </thead>
                <tbody>
                  {data.facilities.map((f) => (
                    <tr key={f.id} className="border-t border-zinc-900 hover:bg-zinc-900/50">
                      <td className="px-3 py-2">
                        <Link href={`/?facility=${f.id}`} className="text-white hover:text-orange-400 inline-flex items-center gap-1">
                          {f.name}
                          <ExternalLink size={11} className="text-zinc-500" />
                        </Link>
                      </td>
                      <td className="px-3 py-2 text-zinc-300">{f.county}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{f.mw_est?.toFixed(0) ?? "—"}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-zinc-400">{f.year_online ?? "—"}</td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {f.total_score !== null ? (
                          <span className={cn(
                            "font-mono font-bold",
                            f.total_score >= 70 ? "text-emerald-400" :
                            f.total_score >= 50 ? "text-amber-400" : "text-red-400",
                          )}>{f.total_score} {f.letter_grade}</span>
                        ) : "—"}
                      </td>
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
          </section>
        </div>

        <div className="space-y-6">
          <div className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
            <div className="text-xs uppercase tracking-wider text-zinc-500 mb-3">GNI Axes</div>
            <div className="h-56">
              <ResponsiveContainer>
                <RadarChart data={radarData}>
                  <PolarGrid stroke="#3f3f46" />
                  <PolarAngleAxis dataKey="axis" tick={{ fill: "#a1a1aa", fontSize: 11 }} />
                  <PolarRadiusAxis domain={[0, 100]} tick={{ fill: "#71717a", fontSize: 9 }} />
                  <Radar dataKey="value" stroke={data.color_hex} fill={data.color_hex} fillOpacity={0.35} />
                </RadarChart>
              </ResponsiveContainer>
            </div>
            <div className="grid grid-cols-2 gap-2 text-xs mt-2">
              {radarData.map((d) => (
                <div key={d.axis} className="border border-zinc-800 rounded p-2">
                  <div className="text-zinc-500">{d.axis}</div>
                  <div className="text-orange-400 font-mono">{Math.round(d.value)}</div>
                </div>
              ))}
            </div>
          </div>

          {data.tradeoffs_text && (
            <div className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
              <div className="text-xs uppercase tracking-wider text-zinc-500 mb-2">Portfolio Tradeoffs</div>
              <p className="text-sm text-zinc-200 leading-relaxed">{data.tradeoffs_text}</p>
            </div>
          )}

          {data.rank_rationale && (
            <div className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
              <div className="text-xs uppercase tracking-wider text-zinc-500 mb-2">Rank Rationale</div>
              <p className="text-sm text-zinc-200 leading-relaxed">{data.rank_rationale}</p>
            </div>
          )}
        </div>
      </div>
    </main>
  );
}
