"use client";
import { useState } from "react";
import { ChevronDown, ChevronUp, ExternalLink, Users, ShieldCheck, Scale, FileText, MessageCircle } from "lucide-react";

// Citizen-facing toolkit: 4 simple questions every resident can answer using
// Hyperscope. Each links to the corresponding part of the app + the
// authoritative external source so users can verify, not just trust.
const TOOLS = [
  {
    Icon: ShieldCheck,
    title: "What are the best practices?",
    body: "10-axis proactiveness rubric synthesized from Sierra Club VA, VACo, and JLARC 2024 — covers noise limits, water disclosure, setbacks, transparency, generator emissions, ratepayer protection, decommissioning bonds.",
    cta: "View the rubric",
    link: "/methodology",
    sources: [
      { name: "Sierra Club VA — Local Guidelines", url: "https://www.sierraclub.org/virginia/local-guidelines-data-centers" },
      { name: "JLARC 2024 Report", url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf" },
    ],
  },
  {
    Icon: Scale,
    title: "Weigh the opportunity costs",
    body: "Every facility shows estimated benefits (tax revenue contribution, jobs, capex, water draw) side-by-side with the operator's actual public commitments. Estimated ≠ committed. Industry-comp numbers are explicit.",
    cta: "Open any facility → Overview tab",
    link: "/",
    sources: [
      { name: "JLARC residential bill impact ($14–$37/mo by 2040)", url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf" },
      { name: "PJM 2025/26 auction (Dominion zone +64%)", url: "https://www.pjm.com/-/media/DotCom/markets-ops/rpm/rpm-auction-info/2025-2026/2025-2026-base-residual-auction-report.pdf" },
    ],
  },
  {
    Icon: FileText,
    title: "Verify your county's ordinance",
    body: "For each of 20 VA counties: in-force ordinances with section numbers, adoption dates, direct links to the county code, plus what's in-draft + proactiveness score against best-practice rubric.",
    cta: "Open Counties index",
    link: "/counties",
    sources: [
      { name: "VACo Loudoun Brief (Oct 2025)", url: "https://www.vaco.org/wp-content/uploads/2025/11/Loudoun-County-Data-VERY-SHORT-Center-Brief-Oct-20-2025.pdf" },
    ],
  },
  {
    Icon: MessageCircle,
    title: "Ask grounded questions",
    body: "The AskAtlas chat is Gemini 2.5 Pro grounded against the Vertex RAG corpus: JLARC 2024 + 134 Loudoun BOS documents + 13 PWC CPA filings + meeting transcripts. Every answer cites its source chunks.",
    cta: "Open AskAtlas (bottom-right ✨)",
    link: "#",
    sources: [
      { name: "Sample queries in /docs/research", url: `${process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000"}/docs` },
    ],
  },
];

export default function CitizenToolkit() {
  const [open, setOpen] = useState(false);
  return (
    <div className="pointer-events-auto">
      <button
        onClick={() => setOpen((v) => !v)}
        className="text-xs px-2 py-1 rounded border border-emerald-500/40 bg-emerald-500/10 text-emerald-200 hover:bg-emerald-500/20 transition-colors inline-flex items-center gap-1"
        title="What can a citizen do with Hyperscope?"
      >
        <Users size={12} /> Citizen toolkit {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>
      {open && (
        <div className="fixed right-5 top-16 z-50 w-[480px] max-w-[92vw] max-h-[80vh] overflow-y-auto border border-emerald-500/40 rounded-lg bg-zinc-950/98 backdrop-blur-md p-4 shadow-2xl">
          <div className="flex items-baseline justify-between mb-2">
            <h3 className="text-sm font-bold text-emerald-300">Use Hyperscope as a citizen</h3>
            <span className="text-[10px] text-zinc-500">verify, don&apos;t just trust</span>
          </div>
          <p className="text-[11px] text-zinc-400 mb-3 leading-relaxed">
            Every fact in the app is tied to a public source so you can cross-check. These are the four things this tool empowers you to do.
          </p>
          <ul className="space-y-3">
            {TOOLS.map((t, i) => (
              <li key={i} className="border-l-2 border-emerald-500/40 pl-3">
                <div className="flex items-center gap-1.5 mb-1">
                  <t.Icon size={13} className="text-emerald-300" />
                  <div className="text-xs font-semibold text-emerald-200">{t.title}</div>
                </div>
                <p className="text-[11px] text-zinc-200 leading-relaxed">{t.body}</p>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-[10px]">
                  <a href={t.link} className="text-emerald-300 hover:underline font-medium">
                    {t.cta} →
                  </a>
                  {t.sources.map((s, j) => (
                    <a key={j} href={s.url} target="_blank" rel="noreferrer"
                       className="text-zinc-400 hover:text-emerald-300 inline-flex items-center gap-0.5">
                      {s.name} <ExternalLink size={8} />
                    </a>
                  ))}
                </div>
              </li>
            ))}
          </ul>
          <div className="text-[10px] text-zinc-500 mt-3 pt-2 border-t border-zinc-800 leading-relaxed">
            Built for the Virginia citizen who shows up to a Board of Supervisors meeting and wants to know what the ordinance actually says — and what the operator actually committed to.
          </div>
        </div>
      )}
    </div>
  );
}
