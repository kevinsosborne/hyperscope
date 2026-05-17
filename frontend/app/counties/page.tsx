"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, DollarSign, Building2, Activity, FileText } from "lucide-react";
import { cn, formatMW } from "@/lib/utils";
import StatePolicyBlock from "@/components/StatePolicyBlock";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type County = {
  name: string;
  slug: string;
  n_facilities: number;
  approx_mw: number;
  tax_revenue_recent_annual_usd: number;
  tax_share_of_county_revenue_pct: number;
  active_policy_stance: string;
  summary: string;
  ordinances?: {
    existing_count: number;
    in_progress_count: number;
    key_event: string | null;
  };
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

const fmtUSD = (n: number) => n >= 1e9 ? `$${(n/1e9).toFixed(1)}B/yr` : n >= 1e6 ? `$${(n/1e6).toFixed(0)}M/yr` : n > 0 ? `$${n.toLocaleString()}/yr` : "—";

export default function CountiesPage() {
  const [counties, setCounties] = useState<County[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch(`${BASE}/atlas/counties`)
      .then(r => r.json()).then(d => setCounties(d.counties)).catch(console.error).finally(() => setLoading(false));
  }, []);

  return (
    <main className="min-h-screen bg-zinc-950 text-white p-6">
      <header className="mb-6">
        <Link href="/" className="text-zinc-400 hover:text-white text-sm inline-flex items-center gap-1">
          <ArrowLeft size={14} /> Back to map
        </Link>
        <h1 className="text-3xl font-black mt-2">Counties</h1>
        <p className="text-zinc-400 text-sm mt-1 max-w-2xl">
          Virginia data-center activity by county. Tax revenue, facility count, current policy stance.
          Click a county for the full wiki + facility list + concern breakdown.
        </p>
      </header>

      <StatePolicyBlock />

      {loading && <div className="text-zinc-400 mt-4">Loading counties…</div>}

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 mt-6">
        {counties.map((c) => (
          <Link
            key={c.slug}
            href={`/county/${c.slug}`}
            className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40 hover:border-orange-500/50 transition-colors block"
          >
            <div className="flex items-baseline justify-between mb-2">
              <h2 className="text-xl font-bold text-white">{c.name}</h2>
              <span className={cn("text-[10px] font-bold uppercase px-2 py-0.5 rounded border", STANCE_COLOR[c.active_policy_stance] || STANCE_COLOR.developing)}>
                {c.active_policy_stance}
              </span>
            </div>
            <div className="grid grid-cols-3 gap-2 mt-3 mb-3">
              <Stat icon={Building2} label="Facilities" value={c.n_facilities} />
              <Stat icon={Activity} label="Load" value={formatMW(c.approx_mw)} />
              <Stat icon={DollarSign} label="Tax rev/yr" value={fmtUSD(c.tax_revenue_recent_annual_usd)} />
            </div>
            {c.tax_share_of_county_revenue_pct > 0 && (
              <div className="text-xs text-zinc-500 mb-2 font-mono">
                Data centers = {c.tax_share_of_county_revenue_pct}% of general fund
              </div>
            )}
            {c.ordinances && (c.ordinances.existing_count > 0 || c.ordinances.in_progress_count > 0) && (
              <div className="flex items-center gap-1.5 mb-2 text-[11px]">
                <FileText size={11} className="text-zinc-500" />
                {c.ordinances.existing_count > 0 && (
                  <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                    {c.ordinances.existing_count} ordinance{c.ordinances.existing_count !== 1 ? "s" : ""} in force
                  </span>
                )}
                {c.ordinances.in_progress_count > 0 && (
                  <span className="px-1.5 py-0.5 rounded bg-blue-500/15 text-blue-300 border border-blue-500/30">
                    {c.ordinances.in_progress_count} in progress
                  </span>
                )}
              </div>
            )}
            <p className="text-xs text-zinc-300 leading-relaxed line-clamp-4">{c.summary}</p>
          </Link>
        ))}
      </div>
    </main>
  );
}

function Stat({ icon: Icon, label, value }: { icon: React.ComponentType<{ size?: number }>; label: string; value: React.ReactNode }) {
  return (
    <div className="border border-zinc-800 rounded p-2">
      <div className="flex items-center gap-1 text-[10px] uppercase text-zinc-500 tracking-wider">
        <Icon size={10} /> {label}
      </div>
      <div className="text-sm text-white font-mono tabular-nums mt-0.5">{value}</div>
    </div>
  );
}
