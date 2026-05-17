"use client";
import { ExternalLink, FileText } from "lucide-react";

export type OrdinanceItem = {
  name: string;
  section?: string;
  adopted?: string;
  amended?: string;
  status?: string;
  stage?: string;
  expected?: string;
  link?: string;
};

export type Ordinances = {
  existing?: OrdinanceItem[];
  in_progress?: OrdinanceItem[];
  key_event?: string;
  source?: string;
};

export default function OrdinanceCard({
  ordinances,
  countyName,
  compact = false,
}: {
  ordinances: Ordinances | null | undefined;
  countyName: string;
  compact?: boolean;
}) {
  if (!ordinances) return null;
  const existing = ordinances.existing || [];
  const inProgress = ordinances.in_progress || [];
  const hasAny = existing.length > 0 || inProgress.length > 0 || ordinances.key_event;
  if (!hasAny) return null;

  return (
    <section className="border border-zinc-800 rounded-lg bg-zinc-900/40 p-4">
      <div className="flex items-center gap-2 mb-3">
        <FileText size={14} className="text-orange-400" />
        <h3 className={compact ? "text-sm font-semibold text-white" : "text-base font-bold text-white"}>
          {countyName} data center ordinances
        </h3>
      </div>

      {ordinances.key_event && (
        <div className="border-l-2 border-orange-500/60 pl-3 py-1 mb-3 text-xs text-zinc-200 leading-relaxed">
          {ordinances.key_event}
        </div>
      )}

      {existing.length > 0 && (
        <div className="mb-3">
          <div className="text-[10px] uppercase text-emerald-400 font-bold mb-1.5">In force</div>
          <ul className="space-y-1.5">
            {existing.map((o, i) => (
              <li key={i} className="text-xs">
                <div className="flex items-baseline justify-between gap-2">
                  {o.link ? (
                    <a href={o.link} target="_blank" rel="noreferrer"
                       className="text-zinc-100 hover:text-orange-300 font-medium inline-flex items-center gap-1">
                      {o.name} <ExternalLink size={9} />
                    </a>
                  ) : (
                    <span className="text-zinc-100 font-medium">{o.name}</span>
                  )}
                </div>
                <div className="text-[11px] text-zinc-500 mt-0.5">
                  {o.section && <span>{o.section}</span>}
                  {o.adopted && <span> · adopted {o.adopted}</span>}
                  {o.amended && <span> · last amended {o.amended}</span>}
                  {o.status && <span> · {o.status}</span>}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}

      {inProgress.length > 0 && (
        <div className="mb-2">
          <div className="text-[10px] uppercase text-blue-400 font-bold mb-1.5">In progress</div>
          <ul className="space-y-1.5">
            {inProgress.map((o, i) => (
              <li key={i} className="text-xs">
                <div className="flex items-baseline justify-between gap-2">
                  {o.link ? (
                    <a href={o.link} target="_blank" rel="noreferrer"
                       className="text-zinc-100 hover:text-blue-300 font-medium inline-flex items-center gap-1">
                      {o.name} <ExternalLink size={9} />
                    </a>
                  ) : (
                    <span className="text-zinc-100 font-medium">{o.name}</span>
                  )}
                </div>
                <div className="text-[11px] text-zinc-500 mt-0.5">
                  {o.stage && <span>stage: {o.stage}</span>}
                  {o.expected && <span> · expected {o.expected}</span>}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}

      {ordinances.source && !compact && (
        <div className="text-[10px] text-zinc-600 mt-2">Source: {ordinances.source}</div>
      )}
    </section>
  );
}
