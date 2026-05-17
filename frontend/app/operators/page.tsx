"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Radar,
  RadarChart,
  PolarGrid,
  PolarAngleAxis,
  PolarRadiusAxis,
  ResponsiveContainer,
} from "recharts";
import { ArrowLeft, RefreshCw } from "lucide-react";
import { formatMW, cn } from "@/lib/utils";

type OperatorRow = {
  operator_id: number;
  name: string;
  slug: string;
  color_hex: string;
  parent_company: string;
  gni_total: number;
  axis_weighted: {
    community_concerns: number;
    mitigations: number;
    best_practices_alignment: number;
    transparency: number;
  };
  n_facilities: number;
  total_mw: number;
};

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

export default function OperatorsPage() {
  const [operators, setOperators] = useState<OperatorRow[]>([]);
  const [sort, setSort] = useState<keyof OperatorRow | "gni">("gni");
  const [hoveredOp, setHoveredOp] = useState<OperatorRow | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch(`${BASE}/atlas/operators`)
      .then((r) => r.json())
      .then((d) => setOperators(d.operators))
      .catch(console.error)
      .finally(() => setLoading(false));
  }, []);

  const sorted = [...operators].sort((a, b) => {
    if (sort === "gni") return (b.gni_total || 0) - (a.gni_total || 0);
    if (sort === "n_facilities") return (b.n_facilities || 0) - (a.n_facilities || 0);
    if (sort === "total_mw") return (b.total_mw || 0) - (a.total_mw || 0);
    if (sort === "name") return a.name.localeCompare(b.name);
    return 0;
  });

  return (
    <main className="min-h-screen bg-zinc-950 text-white p-6">
      <header className="mb-6 flex items-center justify-between">
        <div>
          <Link href="/" className="text-zinc-400 hover:text-white text-sm inline-flex items-center gap-1">
            <ArrowLeft size={14} /> Back to map
          </Link>
          <h1 className="text-3xl font-black mt-1">Operator Leaderboard</h1>
          <p className="text-zinc-400 text-sm mt-1">
            Good Neighbor Index — composite score across 4 axes. <Link href="/methodology" className="text-orange-400 hover:underline">Methodology →</Link>
          </p>
        </div>
        <div className="text-xs text-zinc-500">
          {operators.length} operators · default weights 25/25/25/25
        </div>
      </header>

      {loading && <div className="text-zinc-400">Loading leaderboard…</div>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wider text-zinc-500 border-b border-zinc-800">
                <Th sortKey="name" current={sort} onClick={setSort}>Operator</Th>
                <Th sortKey="n_facilities" current={sort} onClick={setSort} align="right"># Facilities</Th>
                <Th sortKey="total_mw" current={sort} onClick={setSort} align="right">Total MW</Th>
                <th className="py-2 px-2 text-right">Concerns</th>
                <th className="py-2 px-2 text-right">Mitig.</th>
                <th className="py-2 px-2 text-right">BP</th>
                <th className="py-2 px-2 text-right">Transp.</th>
                <Th sortKey="gni" current={sort} onClick={setSort} align="right">GNI</Th>
                <th className="py-2 px-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((op) => (
                <tr
                  key={op.operator_id}
                  className="border-b border-zinc-900 hover:bg-zinc-900/50 cursor-pointer transition-colors"
                  onMouseEnter={() => setHoveredOp(op)}
                >
                  <td className="py-2 px-2">
                    <Link href={`/operator/${op.slug}`} className="flex items-center gap-2 hover:text-orange-400">
                      <span className="w-3 h-3 rounded-full" style={{ background: op.color_hex }} />
                      <span className="font-semibold">{op.name}</span>
                      <span className="text-xs text-zinc-500">{op.parent_company !== "NA" && op.parent_company !== "Various" ? `(${op.parent_company})` : ""}</span>
                    </Link>
                  </td>
                  <td className="py-2 px-2 text-right tabular-nums">{op.n_facilities}</td>
                  <td className="py-2 px-2 text-right tabular-nums">{formatMW(op.total_mw)}</td>
                  <td className="py-2 px-2 text-right tabular-nums text-zinc-300">{Math.round(op.axis_weighted.community_concerns)}</td>
                  <td className="py-2 px-2 text-right tabular-nums text-zinc-300">{Math.round(op.axis_weighted.mitigations)}</td>
                  <td className="py-2 px-2 text-right tabular-nums text-zinc-300">{Math.round(op.axis_weighted.best_practices_alignment)}</td>
                  <td className="py-2 px-2 text-right tabular-nums text-zinc-300">{Math.round(op.axis_weighted.transparency)}</td>
                  <td className="py-2 px-2 text-right">
                    <span className={cn(
                      "tabular-nums font-bold",
                      op.gni_total >= 70 ? "text-emerald-400" :
                      op.gni_total >= 50 ? "text-amber-400" : "text-red-400"
                    )}>
                      {op.gni_total}
                    </span>
                  </td>
                  <td className="py-2 px-2 text-right">
                    <RunFreshButton slug={op.slug} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="lg:col-span-1">
          <div className="sticky top-6 border border-zinc-800 rounded-lg p-4 bg-zinc-900/40">
            <div className="text-xs uppercase text-zinc-500 mb-2">Operator Radar</div>
            {hoveredOp ? (
              <>
                <div className="flex items-center gap-2 mb-3">
                  <span className="w-3 h-3 rounded-full" style={{ background: hoveredOp.color_hex }} />
                  <div className="font-bold text-white">{hoveredOp.name}</div>
                </div>
                <div className="text-3xl font-black text-orange-400 mb-1">{hoveredOp.gni_total}<span className="text-zinc-500 text-sm">/100</span></div>
                <div className="text-xs text-zinc-400 mb-3">{hoveredOp.n_facilities} facilities · {formatMW(hoveredOp.total_mw)}</div>
                <div className="h-64">
                  <ResponsiveContainer>
                    <RadarChart
                      data={[
                        { axis: "Concerns", value: hoveredOp.axis_weighted.community_concerns },
                        { axis: "Mitigations", value: hoveredOp.axis_weighted.mitigations },
                        { axis: "Best Practices", value: hoveredOp.axis_weighted.best_practices_alignment },
                        { axis: "Transparency", value: hoveredOp.axis_weighted.transparency },
                      ]}
                    >
                      <PolarGrid stroke="#3f3f46" />
                      <PolarAngleAxis dataKey="axis" tick={{ fill: "#a1a1aa", fontSize: 11 }} />
                      <PolarRadiusAxis domain={[0, 100]} tick={{ fill: "#71717a", fontSize: 9 }} />
                      <Radar dataKey="value" stroke={hoveredOp.color_hex} fill={hoveredOp.color_hex} fillOpacity={0.3} />
                    </RadarChart>
                  </ResponsiveContainer>
                </div>
              </>
            ) : (
              <div className="text-zinc-500 text-sm">Hover an operator row.</div>
            )}
          </div>
        </div>
      </div>
    </main>
  );
}

function Th({
  children,
  sortKey,
  current,
  onClick,
  align,
}: {
  children: React.ReactNode;
  sortKey: keyof OperatorRow | "gni";
  current: keyof OperatorRow | "gni";
  onClick: (k: keyof OperatorRow | "gni") => void;
  align?: "left" | "right";
}) {
  const active = current === sortKey;
  return (
    <th
      className={cn("py-2 px-2 cursor-pointer hover:text-white", active && "text-orange-400", align === "right" && "text-right")}
      onClick={() => onClick(sortKey)}
    >
      {children}{active ? " ▾" : ""}
    </th>
  );
}

function RunFreshButton({ slug }: { slug: string }) {
  const [running, setRunning] = useState(false);
  const handle = async () => {
    setRunning(true);
    try {
      await fetch(`${BASE}/pipeline/run/operator`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ operator_slug: slug }),
      });
    } finally {
      setTimeout(() => setRunning(false), 2500);
    }
  };
  return (
    <button
      onClick={handle}
      disabled={running}
      className="text-xs text-orange-400 hover:text-orange-300 inline-flex items-center gap-1 disabled:opacity-50"
    >
      <RefreshCw size={11} className={running ? "animate-spin" : ""} />
      {running ? "running" : "refresh"}
    </button>
  );
}
