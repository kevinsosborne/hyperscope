"use client";
import { useEffect, useState } from "react";
import { ExternalLink, Scale, Gauge } from "lucide-react";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type Stat = {
  metric: string;
  value: string;
  share?: string;
  interpretation?: string;
  source: string;
  source_url: string;
};

type Item = {
  name: string;
  kind: string;
  date?: string;
  effective?: string;
  summary: string;
  implications?: string[];
  link: string;
  bills?: { id: string; title: string; status: string }[];
};

type StatePolicy = {
  state: string;
  summary_oneline: string;
  headline_stats: Stat[];
  items: Item[];
  advocacy_orgs?: { name: string; focus: string; url: string }[];
  updated: string;
};

export default function StatePolicyBlock() {
  const [data, setData] = useState<StatePolicy | null>(null);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    fetch(`${BASE}/state/virginia`)
      .then((r) => r.json())
      .then(setData)
      .catch((e) => console.error("state policy fetch failed", e));
  }, []);

  if (!data) return null;

  return (
    <section className="border border-orange-500/30 rounded-lg bg-gradient-to-br from-zinc-900/80 to-zinc-950 p-5 mb-6">
      <div className="flex items-baseline justify-between gap-4 mb-3">
        <div className="flex items-center gap-2">
          <Scale size={18} className="text-orange-400" />
          <h2 className="text-lg font-bold text-white">Virginia state policy landscape</h2>
        </div>
        <button
          onClick={() => setExpanded((v) => !v)}
          className="text-xs text-orange-300 hover:underline"
        >
          {expanded ? "Hide detail" : "Show detail"}
        </button>
      </div>
      <p className="text-sm text-zinc-300 mb-4 leading-relaxed">{data.summary_oneline}</p>

      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-2 mb-4">
        {data.headline_stats.map((s, i) => (
          <a
            key={i}
            href={s.source_url}
            target="_blank"
            rel="noreferrer"
            className="border border-zinc-800 rounded p-2 bg-zinc-950/70 hover:border-orange-500/40 transition-colors block"
            title={s.interpretation || s.metric}
          >
            <div className="text-[10px] uppercase text-zinc-500 leading-tight">{s.metric}</div>
            <div className="text-sm text-white font-bold mt-1">{s.value}</div>
            {s.share && <div className="text-[10px] text-orange-300 mt-0.5">{s.share}</div>}
            <div className="text-[9px] text-zinc-600 mt-1 inline-flex items-center gap-0.5">
              <Gauge size={8} /> {s.source.split(" ")[0]}
            </div>
          </a>
        ))}
      </div>

      {expanded && (
        <div className="space-y-3 border-t border-zinc-800 pt-4">
          {data.items.map((it, i) => (
            <div key={i} className="border border-zinc-800 rounded p-3 bg-zinc-950/40">
              <div className="flex items-baseline justify-between gap-2 mb-1">
                <a
                  href={it.link}
                  target="_blank"
                  rel="noreferrer"
                  className="text-orange-300 hover:underline font-semibold text-sm inline-flex items-center gap-1"
                >
                  {it.name} <ExternalLink size={10} />
                </a>
                <span className="text-[10px] uppercase text-zinc-500">{it.kind}</span>
              </div>
              <div className="text-xs text-zinc-500 mb-1 font-mono">
                {it.date && `Date: ${it.date}`}
                {it.effective && ` · Effective: ${it.effective}`}
              </div>
              <p className="text-xs text-zinc-300 leading-relaxed">{it.summary}</p>
              {it.implications && it.implications.length > 0 && (
                <ul className="mt-2 space-y-1 text-xs text-zinc-400">
                  {it.implications.map((imp, j) => (
                    <li key={j} className="flex items-start gap-1.5">
                      <span className="text-orange-500 mt-0.5">→</span>
                      <span>{imp}</span>
                    </li>
                  ))}
                </ul>
              )}
              {it.bills && it.bills.length > 0 && (
                <div className="mt-2 space-y-1">
                  {it.bills.map((b, j) => (
                    <div key={j} className="text-[11px] text-zinc-400">
                      <span className="font-mono text-orange-300">{b.id}</span> {b.title} — <em>{b.status}</em>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
          <div className="text-[10px] text-zinc-600 text-right">Updated: {data.updated}</div>
        </div>
      )}
    </section>
  );
}
