"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, TrendingUp, Zap, Ruler, Building2, ExternalLink, Droplet, DollarSign, Clock, Users, Wind, FileText } from "lucide-react";
import { AreaChart, Area, LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from "recharts";
import { fetchAtlas, type Facility } from "@/lib/api";

type GrowthRow = {
  year: number;
  facilities_cum: number;
  facilities_built: number;
  mw_cum: number;
  mw_built: number;
  gfa_cum: number;
  gfa_built: number;
};

type FacilityWithGFA = Facility & {
  planned_gfa?: number | null;
  approved_gfa?: number | null;
  permitted_gfa?: number | null;
  rea_taxed_gfa?: number | null;
};

const YEAR_MIN = 2000;
const YEAR_MAX = 2026;

function bestGFA(f: FacilityWithGFA): number {
  return f.rea_taxed_gfa || f.permitted_gfa || f.approved_gfa || f.planned_gfa || 0;
}

function fmtMW(n: number): string {
  return `${(n / 1000).toFixed(1)} GW`;
}
function fmtGFA(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)}B sqft`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(0)}M sqft`;
  return `${(n / 1e3).toFixed(0)}K sqft`;
}

export default function GrowthPage() {
  const [facilities, setFacilities] = useState<FacilityWithGFA[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchAtlas()
      .then((d) => setFacilities(d as FacilityWithGFA[]))
      .catch(console.error)
      .finally(() => setLoading(false));
  }, []);

  const rows: GrowthRow[] = useMemo(() => {
    const buckets = new Map<number, { count: number; mw: number; gfa: number }>();
    for (const f of facilities) {
      const y = f.year_online;
      if (!y || y < YEAR_MIN || y > YEAR_MAX) continue;
      const b = buckets.get(y) || { count: 0, mw: 0, gfa: 0 };
      b.count += 1;
      b.mw += f.mw_est || 0;
      b.gfa += bestGFA(f);
      buckets.set(y, b);
    }
    let cumCount = 0, cumMw = 0, cumGfa = 0;
    const out: GrowthRow[] = [];
    for (let y = YEAR_MIN; y <= YEAR_MAX; y++) {
      const b = buckets.get(y) || { count: 0, mw: 0, gfa: 0 };
      cumCount += b.count;
      cumMw += b.mw;
      cumGfa += b.gfa;
      out.push({
        year: y,
        facilities_built: b.count,
        facilities_cum: cumCount,
        mw_built: Math.round(b.mw),
        mw_cum: Math.round(cumMw),
        gfa_built: Math.round(b.gfa),
        gfa_cum: Math.round(cumGfa),
      });
    }
    return out;
  }, [facilities]);

  const totals = rows[rows.length - 1] || { facilities_cum: 0, mw_cum: 0, gfa_cum: 0 };
  const yearKnownCount = facilities.filter((f) => f.year_online).length;

  return (
    <main className="min-h-screen bg-zinc-950 text-white p-6">
      <header className="max-w-6xl mx-auto mb-6">
        <Link href="/" className="text-zinc-400 hover:text-white text-sm inline-flex items-center gap-1">
          <ArrowLeft size={14} /> Back to map
        </Link>
        <h1 className="text-3xl font-black mt-1 flex items-center gap-3">
          <TrendingUp size={28} className="text-orange-400" /> Virginia data-center growth
        </h1>
        <p className="text-zinc-400 text-sm mt-2 max-w-3xl leading-relaxed">
          Cumulative facilities, megawatt load, and built square footage by year online, derived from the Hyperscope atlas (PEC + Baxtel + Loudoun GIS + curated).
        </p>
      </header>

      <div className="max-w-6xl mx-auto grid grid-cols-1 md:grid-cols-3 gap-3 mb-6">
        <div className="border border-orange-500/40 rounded-lg p-4 bg-zinc-900/40">
          <div className="text-[10px] uppercase tracking-wider text-orange-300 font-bold flex items-center gap-1 mb-1">
            <Building2 size={11} /> Facilities online
          </div>
          <div className="text-3xl font-black text-orange-400">{totals.facilities_cum.toLocaleString()}</div>
          <div className="text-[11px] text-zinc-500 mt-1">cumulative through {YEAR_MAX}</div>
        </div>
        <div className="border border-amber-500/40 rounded-lg p-4 bg-zinc-900/40">
          <div className="text-[10px] uppercase tracking-wider text-amber-300 font-bold flex items-center gap-1 mb-1">
            <Zap size={11} /> MW load
          </div>
          <div className="text-3xl font-black text-amber-400">{fmtMW(totals.mw_cum)}</div>
          <div className="text-[11px] text-zinc-500 mt-1">summed estimated load</div>
        </div>
        <div className="border border-emerald-500/40 rounded-lg p-4 bg-zinc-900/40">
          <div className="text-[10px] uppercase tracking-wider text-emerald-300 font-bold flex items-center gap-1 mb-1">
            <Ruler size={11} /> Built square footage
          </div>
          <div className="text-3xl font-black text-emerald-400">{fmtGFA(totals.gfa_cum)}</div>
          <div className="text-[11px] text-zinc-500 mt-1">where GFA reported (PWC-rich)</div>
        </div>
      </div>

      {/* Trend cards — authoritative narrative + sources (PEC + JLARC + PJM + Sierra Club anchored) */}
      <section className="max-w-6xl mx-auto mb-8">
        <h2 className="text-lg font-bold text-orange-300 mb-1">The 7 growth trends every citizen should know</h2>
        <p className="text-[12px] text-zinc-500 mb-4 leading-relaxed">
          Curated from <a href="https://www.pecva.org/work/energy-work/data-center-resources-for-communities-community-leaders-elected-officials/" target="_blank" rel="noreferrer" className="text-orange-300 hover:underline">PEC&apos;s data-center resources hub</a>, JLARC 2024, SCC PUR-2025-00058, Dominion 2024 IRP, PJM 2025/26 capacity auction. Every claim links to its primary source.
        </p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {[
            {
              Icon: Zap, color: "text-amber-300", border: "border-amber-500/40",
              title: "Energy demand doubles by 2030",
              body: "JLARC Report 598 (Dec 2024): statewide data-center electricity demand will double by 2030, requiring 13+ GW of new generation per Dominion's 2024 IRP.",
              src: "JLARC Report 598 (Dec 9, 2024)",
              url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf",
            },
            {
              Icon: DollarSign, color: "text-rose-300", border: "border-rose-500/40",
              title: "Residential bills: +$14 to +$37/mo by 2040",
              body: "JLARC projects Dominion residential customers' generation+transmission costs rise $14-$37/mo in constant 2024 dollars by 2040 — directly attributable to data-center demand.",
              src: "JLARC Ch.4 Table 4-2",
              url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf",
            },
            {
              Icon: TrendingUp, color: "text-purple-300", border: "border-purple-500/40",
              title: "PJM Dominion zone +64% capacity premium",
              body: "PJM 2025/26 Base Residual Auction: Dominion zone cleared at $444.26/MW-day (vs $269.92 RTO-wide). Independent analysts attribute ~63% of the spike to data-center demand.",
              src: "PJM 2025/26 BRA Report",
              url: "https://www.pjm.com/-/media/DotCom/markets-ops/rpm/rpm-auction-info/2025-2026/2025-2026-base-residual-auction-report.pdf",
            },
            {
              Icon: Clock, color: "text-blue-300", border: "border-blue-500/40",
              title: "7-year wait for power hookups",
              body: "Bloomberg (Aug 2024): new data centers in Virginia face multi-year waits for transmission interconnection due to grid constraints. SCC GS-5 rate class (effective 2027) was the regulator's response.",
              src: "Bloomberg via PEC",
              url: "https://www.bloomberg.com/news/articles/2024-08-29/data-centers-face-seven-year-wait-for-power-hookups-in-virginia",
            },
            {
              Icon: Droplet, color: "text-cyan-300", border: "border-cyan-500/40",
              title: "AI cooling water — largely undisclosed",
              body: "Li et al. (2023) document AI data centers' significant + largely undisclosed water footprints. Virginia DEQ tracks air permits but not site-level water draw.",
              src: "Li et al. 2023 (arXiv)",
              url: "https://arxiv.org/abs/2304.03271",
            },
            {
              Icon: Wind, color: "text-emerald-300", border: "border-emerald-500/40",
              title: "Gas plants + pipelines follow the load",
              body: "IEEFA (Jan 2025): data center growth in Southeast US is driving new natural gas peaker plants and pipeline expansions, locking in fossil emissions for decades.",
              src: "IEEFA Southeast Buildout Brief",
              url: "https://ieefa.org/resources/data-centers-drive-buildout-gas-power-plants-and-pipelines-southeast",
            },
            {
              Icon: Users, color: "text-orange-300", border: "border-orange-500/40",
              title: "7 of 10 Americans oppose nearby data centers",
              body: "Washington Post (May 2026): 70% of Americans said they would oppose a data center being built near their community. Public sentiment is hardening.",
              src: "Washington Post poll",
              url: "https://www.washingtonpost.com/nation/2026/05/13/7-10-americans-oppose-data-centers-being-built-their-communities/",
            },
            {
              Icon: FileText, color: "text-amber-300", border: "border-amber-500/40",
              title: "Ratepayer subsidy of Big Tech",
              body: "Harvard EELP (Mar 2025): utility customers are subsidizing data-center infrastructure expansion through rate increases — a structural cost shift the SCC GS-5 ruling tries to reverse.",
              src: "Harvard Law EELP",
              url: "https://eelp.law.harvard.edu/extracting-profits-from-the-public-how-utility-ratepayers-are-paying-for-big-techs-power/",
            },
          ].map((c, i) => (
            <div key={i} className={`border ${c.border} rounded-lg p-3 bg-zinc-900/40`}>
              <div className="flex items-center gap-2 mb-1">
                <c.Icon size={15} className={c.color} />
                <div className={`text-sm font-bold ${c.color}`}>{c.title}</div>
              </div>
              <p className="text-xs text-zinc-200 leading-relaxed mb-2">{c.body}</p>
              <a href={c.url} target="_blank" rel="noreferrer" className="text-[10px] text-zinc-400 hover:text-orange-300 inline-flex items-center gap-0.5">
                {c.src} <ExternalLink size={9} />
              </a>
            </div>
          ))}
        </div>
      </section>

      <section className="max-w-6xl mx-auto mb-6 border border-orange-500/30 rounded-lg p-4 bg-orange-500/5">
        <h2 className="text-sm font-bold text-orange-300 mb-2">Hyperscope&apos;s Virginia atlas — what we count below</h2>
        <p className="text-xs text-zinc-300 leading-relaxed">
          Charts below are derived from the Hyperscope facility atlas (1,027 facilities, sources: PEC ArcGIS, Baxtel, Loudoun GIS, curated). Year-online + MW are best-available estimates; gross floor area (GFA) is reported reliably only for Prince William County + a subset of PEC Loudoun records. Use as <em>directional truth</em>, not absolute.
        </p>
      </section>

      {loading && <div className="max-w-6xl mx-auto text-zinc-400">Loading…</div>}

      {!loading && (
        <div className="max-w-6xl mx-auto space-y-6">
          {/* MW over time */}
          <section className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
            <h2 className="text-base font-bold text-white mb-1 flex items-center gap-2">
              <Zap size={16} className="text-amber-400" /> Energy demand growth (MW)
            </h2>
            <p className="text-[11px] text-zinc-500 mb-3 leading-relaxed">
              Cumulative + per-year megawatts built. Lines up w/ JLARC&apos;s projection that statewide DC demand doubles by 2030 — needing 13+ GW of new generation per Dominion&apos;s 2024 IRP.
            </p>
            <div style={{ width: "100%", height: 280 }}>
              <ResponsiveContainer>
                <AreaChart data={rows} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis dataKey="year" tick={{ fill: "#94a3b8", fontSize: 11 }} stroke="#334155" />
                  <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} stroke="#334155" tickFormatter={(v) => `${(v/1000).toFixed(1)}GW`} />
                  <Tooltip
                    contentStyle={{ background: "#0f172a", border: "1px solid #334155", color: "#fff", fontSize: 12 }}
                    formatter={(v: number) => `${v.toLocaleString()} MW`}
                  />
                  <Legend wrapperStyle={{ color: "#cbd5e1", fontSize: 11 }} />
                  <Area type="monotone" dataKey="mw_cum" stroke="#F59E0B" fill="#F59E0B" fillOpacity={0.25} strokeWidth={2} name="Cumulative MW" />
                  <Area type="monotone" dataKey="mw_built" stroke="#FF6B35" fill="#FF6B35" fillOpacity={0.5} strokeWidth={1.5} name="MW built this year" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </section>

          {/* GFA over time */}
          <section className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
            <h2 className="text-base font-bold text-white mb-1 flex items-center gap-2">
              <Ruler size={16} className="text-emerald-400" /> Built square footage
            </h2>
            <p className="text-[11px] text-zinc-500 mb-3 leading-relaxed">
              Cumulative reported gross floor area. Data thin outside Prince William County (only PWC + a subset of PEC Loudoun records publish GFA). Use as floor-of-truth, not ceiling.
            </p>
            <div style={{ width: "100%", height: 240 }}>
              <ResponsiveContainer>
                <AreaChart data={rows} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis dataKey="year" tick={{ fill: "#94a3b8", fontSize: 11 }} stroke="#334155" />
                  <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} stroke="#334155" tickFormatter={(v) => v >= 1e6 ? `${(v/1e6).toFixed(0)}M` : v >= 1e3 ? `${(v/1e3).toFixed(0)}K` : `${v}`} />
                  <Tooltip
                    contentStyle={{ background: "#0f172a", border: "1px solid #334155", color: "#fff", fontSize: 12 }}
                    formatter={(v: number) => `${v.toLocaleString()} sqft`}
                  />
                  <Area type="monotone" dataKey="gfa_cum" stroke="#10B981" fill="#10B981" fillOpacity={0.25} strokeWidth={2} name="Cumulative GFA" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </section>

          {/* Facility count over time */}
          <section className="border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
            <h2 className="text-base font-bold text-white mb-1 flex items-center gap-2">
              <Building2 size={16} className="text-orange-400" /> Facility count
            </h2>
            <p className="text-[11px] text-zinc-500 mb-3 leading-relaxed">
              {totals.facilities_cum.toLocaleString()} of {facilities.length.toLocaleString()} atlas facilities have a reported year-online ({yearKnownCount.toLocaleString()} actually known). Unreported facilities are not plotted.
            </p>
            <div style={{ width: "100%", height: 260 }}>
              <ResponsiveContainer>
                <BarChart data={rows} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis dataKey="year" tick={{ fill: "#94a3b8", fontSize: 11 }} stroke="#334155" />
                  <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} stroke="#334155" />
                  <Tooltip
                    contentStyle={{ background: "#0f172a", border: "1px solid #334155", color: "#fff", fontSize: 12 }}
                  />
                  <Legend wrapperStyle={{ color: "#cbd5e1", fontSize: 11 }} />
                  <Bar dataKey="facilities_built" fill="#FF6B35" name="Built this year" />
                  <Line type="monotone" dataKey="facilities_cum" stroke="#A78BFA" strokeWidth={2} dot={false} name="Cumulative" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="text-[11px] text-zinc-500 border-t border-zinc-800 pt-4 leading-relaxed">
            <strong className="text-zinc-300">Honest caveats:</strong> year-online + MW are best-available estimates from PEC / Baxtel / Loudoun GIS; some facilities lack one or both. GFA is reported reliably only in Prince William County (planned/approved/permitted/REA-taxed) and a subset of PEC Loudoun records. The trend curve is directionally correct but the absolute values understate true totals.
          </section>
        </div>
      )}
    </main>
  );
}
