"use client";
import Link from "next/link";
import { ArrowLeft, ExternalLink, Users, ShieldCheck, Scale, FileText, MessageCircle } from "lucide-react";

const TOOLS = [
  {
    Icon: ShieldCheck,
    title: "What are the best practices?",
    body: "10-axis proactiveness rubric synthesized from Sierra Club VA, VACo, and JLARC 2024 — covers noise limits, water disclosure, setbacks, transparency, generator emissions, ratepayer protection, decommissioning bonds.",
    cta: "View the rubric →",
    link: "/methodology",
    sources: [
      { name: "Sierra Club VA — Local Guidelines", url: "https://www.sierraclub.org/virginia/local-guidelines-data-centers" },
      { name: "JLARC 2024 Report", url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf" },
      { name: "VACo Loudoun Brief (Oct 2025)", url: "https://www.vaco.org/wp-content/uploads/2025/11/Loudoun-County-Data-VERY-SHORT-Center-Brief-Oct-20-2025.pdf" },
    ],
  },
  {
    Icon: Scale,
    title: "Weigh the opportunity costs",
    body: "Every facility shows estimated benefits (tax revenue contribution, jobs, capex, water draw) side-by-side with the operator's actual public commitments. Estimated ≠ committed. Industry-comp numbers are explicit.",
    cta: "Open any facility → Overview tab →",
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
    cta: "Open Counties index →",
    link: "/counties",
    sources: [
      { name: "VACo Loudoun Brief (Oct 2025)", url: "https://www.vaco.org/wp-content/uploads/2025/11/Loudoun-County-Data-VERY-SHORT-Center-Brief-Oct-20-2025.pdf" },
    ],
  },
  {
    Icon: MessageCircle,
    title: "Ask grounded questions",
    body: "The AskAtlas chat is Gemini 2.5 Pro grounded against the Vertex RAG corpus: JLARC 2024 + 134 Loudoun BOS documents + 13 PWC CPA filings + meeting transcripts. Every answer cites its source chunks.",
    cta: "Open AskAtlas (bottom-right ✨) →",
    link: "/",
    sources: [
      { name: "Backend API docs", url: `${process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000"}/docs` },
    ],
  },
];

export default function CitizenToolkitPage() {
  return (
    <main className="min-h-screen bg-zinc-950 text-white p-6">
      <header className="max-w-4xl mx-auto mb-8">
        <Link href="/" className="text-zinc-400 hover:text-white text-sm inline-flex items-center gap-1">
          <ArrowLeft size={14} /> Back to map
        </Link>
        <h1 className="text-3xl font-black mt-3 flex items-center gap-3">
          <Users size={28} className="text-emerald-400" /> Citizen toolkit
        </h1>
        <p className="text-zinc-400 text-sm mt-2 max-w-2xl">
          Four things Hyperscope empowers a Virginia citizen to do. Every fact is tied to a public source so you can cross-check — verify, don&apos;t just trust.
        </p>
      </header>

      <div className="max-w-4xl mx-auto grid grid-cols-1 md:grid-cols-2 gap-4">
        {TOOLS.map((t, i) => (
          <section key={i} className="border border-emerald-500/30 rounded-lg p-5 bg-emerald-500/5">
            <div className="flex items-center gap-2 mb-3">
              <t.Icon size={20} className="text-emerald-300" />
              <h2 className="text-base font-bold text-emerald-200">{t.title}</h2>
            </div>
            <p className="text-sm text-zinc-200 leading-relaxed mb-3">{t.body}</p>
            <Link href={t.link} className="text-sm text-emerald-300 hover:underline font-medium block mb-3">
              {t.cta}
            </Link>
            <div className="border-t border-zinc-800 pt-3 space-y-1.5">
              <div className="text-[10px] uppercase text-zinc-500 font-semibold mb-1">Authoritative sources</div>
              {t.sources.map((s, j) => (
                <a key={j} href={s.url} target="_blank" rel="noreferrer"
                   className="text-xs text-zinc-400 hover:text-emerald-300 inline-flex items-center gap-1 block">
                  {s.name} <ExternalLink size={10} />
                </a>
              ))}
            </div>
          </section>
        ))}
      </div>

      <div className="max-w-4xl mx-auto mt-8 text-xs text-zinc-500 border-t border-zinc-800 pt-4 leading-relaxed">
        Built for the Virginia citizen who shows up to a Board of Supervisors meeting and wants to know what the ordinance actually says — and what the operator actually committed to.
      </div>
    </main>
  );
}
