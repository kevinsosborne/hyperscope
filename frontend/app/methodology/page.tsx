"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, RotateCcw, AlertTriangle, CheckCircle2, ExternalLink } from "lucide-react";
import * as Slider from "@radix-ui/react-slider";
import { cn } from "@/lib/utils";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type OperatorRow = {
  operator_id: number;
  name: string;
  slug: string;
  color_hex: string;
  gni_total: number;
  n_facilities: number;
  total_mw: number;
};

type Coverage = {
  total_facilities: number;
  scored_facilities: number;
  total_counties: number;
  counties_with_ordinances: number;
  counties_with_proactiveness: number;
  total_concerns: number;
  facilities_with_concerns: number;
  total_mitigations: number;
  facilities_with_mitigations: number;
  total_news: number;
};

export default function MethodologyPage() {
  const [w_concerns, setWConcerns] = useState(25);
  const [w_proactive, setWProactive] = useState(35);
  const [w_bp, setWBp] = useState(25);
  const [w_transp, setWTransp] = useState(15);
  const [operators, setOperators] = useState<OperatorRow[]>([]);
  const [coverage, setCoverage] = useState<Coverage | null>(null);

  useEffect(() => {
    const total = w_concerns + w_proactive + w_bp + w_transp;
    const q = new URLSearchParams({
      w_concerns: String(w_concerns / total),
      w_mitig: String(w_proactive / total),
      w_bp: String(w_bp / total),
      w_transp: String(w_transp / total),
    });
    fetch(`${BASE}/atlas/operators?${q}`)
      .then((r) => r.json())
      .then((d) => setOperators(d.operators))
      .catch(console.error);
    // Coverage: best-effort fetch
    fetch(`${BASE}/atlas`)
      .then((r) => r.json())
      .then((d) => {
        const total = d.facilities.length;
        const inv = d.facilities.filter((f: { is_inventory_only?: number }) => f.is_inventory_only === 1).length;
        setCoverage((prev) => ({
          ...(prev || ({} as Coverage)),
          total_facilities: total,
          scored_facilities: total - inv,
        }));
      })
      .catch(console.error);
  }, [w_concerns, w_proactive, w_bp, w_transp]);

  const reset = () => {
    setWConcerns(25); setWProactive(35); setWBp(25); setWTransp(15);
  };

  return (
    <main className="min-h-screen bg-zinc-950 text-white p-6">
      <header className="max-w-5xl mx-auto mb-6">
        <Link href="/" className="text-zinc-400 hover:text-white text-sm inline-flex items-center gap-1">
          <ArrowLeft size={14} /> Back to map
        </Link>
        <h1 className="text-3xl font-black mt-1">Methodology</h1>
        <p className="text-zinc-400 text-sm mt-2 max-w-3xl leading-relaxed">
          Hyperscope&apos;s Good Neighbor Index (GNI) is a transparent 4-axis composite scored from public records.
          Below: what we measure, what data backs each axis, and where the data is thin so you can judge fit for purpose.
        </p>
      </header>

      <section className="max-w-5xl mx-auto mb-6 border border-amber-500/40 rounded-lg bg-amber-500/5 p-4">
        <div className="flex items-center gap-2 mb-2 text-amber-300">
          <AlertTriangle size={16} /> <h2 className="text-sm font-bold uppercase tracking-wide">Honest data coverage — read this first</h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-sm text-zinc-200 leading-relaxed">
          <div>
            <div className="text-xs uppercase text-zinc-500 font-semibold mb-1">Atlas reach</div>
            <ul className="space-y-1 text-xs">
              <li>• <strong>{coverage?.total_facilities ?? "..."}</strong> total facilities tracked (PEC + Loudoun GIS + Baxtel + curated)</li>
              <li>• <strong>~11 facilities fully analyzed</strong> w/ Vertex RAG best-practices + Claude synthesis</li>
              <li>• <strong>20 of 134 VA counties</strong> have curated wiki + ordinances + proactiveness scoring</li>
              <li>• <strong>741 verbatim citizen concerns</strong> across 5 facilities w/ meeting transcripts (most concentrated on PW Digital Gateway, Belmont, PEC Loudoun)</li>
            </ul>
          </div>
          <div>
            <div className="text-xs uppercase text-zinc-500 font-semibold mb-1">Where data is thin</div>
            <ul className="space-y-1 text-xs">
              <li>• <span className="text-rose-300">~99% of facilities have no extracted concerns</span> — we only mined meeting transcripts for facilities w/ matched YouTube/Granicus videos</li>
              <li>• <span className="text-rose-300">21 of {coverage?.total_facilities ?? "1027"} facilities have any documented operator commitments</span> — proffer scraping is manual</li>
              <li>• <span className="text-rose-300">11 of {coverage?.total_facilities ?? "1027"} have best-practices scores</span> — Vertex RAG run was demo-set only</li>
              <li>• <strong>GNI is meaningful only for the fully-analyzed 11 + their operators.</strong> Other 1,016 facilities are <em>inventory-only</em> markers, not scored.</li>
            </ul>
          </div>
        </div>
      </section>

      <div className="max-w-5xl mx-auto grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div>
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-xl font-bold">The 4 axes — what we actually compute</h2>
            <button onClick={reset} className="text-xs text-orange-400 hover:text-orange-300 inline-flex items-center gap-1">
              <RotateCcw size={12} /> reset
            </button>
          </div>
          <div className="space-y-4 border border-zinc-800 rounded-lg p-5 bg-zinc-900/40">
            <Weight
              label="Community Concerns"
              desc="Inverse score from extracted BOS / planning commission quotes."
              status="partial"
              evidence="741 verbatim quotes across 5 facilities w/ meeting transcripts. Most facilities have ZERO concerns because we lacked transcript coverage — absence of data ≠ absence of concern. Treat as 'meeting-transcript signal' only."
              value={w_concerns}
              onChange={setWConcerns}
            />
            <Weight
              label="Ordinance Proactiveness (county)"
              desc="10-axis rubric (Sierra Club VA + VACo + JLARC anchored). Replaces broken 'Mitigations' axis."
              status="good"
              evidence="20 of 20 curated counties scored. Each facility inherits its county's score. Top: Fauquier 44/D. PWC 42/D. Loudoun 35/F. The 'Virginia counties have procedural reforms but performance-standard codification gaps' finding."
              value={w_proactive}
              onChange={setWProactive}
            />
            <Weight
              label="Best-Practices Alignment"
              desc="Vertex RAG-grounded comparison to JLARC 2024 + Loudoun overlay + PWC DCOZO. Operator + facility level."
              status="partial"
              evidence="11 facilities fully scored via Gemini 2.5 Pro + Vertex RAG. Each axis cites a JLARC page chunk. Other 1,016 facilities: no score."
              value={w_bp}
              onChange={setWBp}
            />
            <Weight
              label="Transparency"
              desc="Public ESG disclosure, open houses held, response to journalists, granular MW reporting."
              status="partial"
              evidence="Scored for 11 demo facilities. Mostly operator-level signal (Microsoft + Google publish ESG; AWS less granular)."
              value={w_transp}
              onChange={setWTransp}
            />
          </div>

          <div className="mt-4 text-xs text-zinc-500 leading-relaxed space-y-2">
            <div>Composite formula:</div>
            <div className="font-mono text-zinc-300 bg-zinc-900 p-2 rounded">
              GNI = w₁·concerns + w₂·proactiveness + w₃·best_practices + w₄·transparency
            </div>
            <div>Weights normalize to 1.0. Each axis is 0–100. GNI is 0–100. <strong>Computed only for the 11 fully-analyzed facilities + their operators.</strong></div>
          </div>

          <div className="mt-4 border border-zinc-800 rounded p-3 bg-zinc-950 text-xs">
            <div className="text-zinc-500 font-semibold mb-1">What we removed + why</div>
            <ul className="space-y-1 text-zinc-300">
              <li>• <strong>Mitigations axis</strong> dropped — only 21 commitments across 5 facilities; proffer scraping wasn&apos;t feasible at hackathon scale.</li>
              <li>• <strong>Replaced with Ordinance Proactiveness</strong> — county-level rubric we already scored for all 20 enriched counties; better data, same intent.</li>
            </ul>
          </div>
        </div>

        <div>
          <h2 className="text-xl font-bold mb-3">Live re-rank (operators only)</h2>
          <p className="text-xs text-zinc-500 mb-2 leading-relaxed">
            Drag axis weights left to see how operator rankings shift. Operator GNI aggregates the 11 scored facilities — operators w/ no scored facilities show GNI = NaN / 0.
          </p>
          <div className="border border-zinc-800 rounded-lg bg-zinc-900/40 max-h-[60vh] overflow-y-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-zinc-900 z-10">
                <tr className="text-xs uppercase text-zinc-500">
                  <th className="text-left px-3 py-2">#</th>
                  <th className="text-left px-3 py-2">Operator</th>
                  <th className="text-right px-3 py-2">GNI</th>
                  <th className="text-right px-3 py-2">Facilities</th>
                </tr>
              </thead>
              <tbody>
                {operators.map((op, i) => (
                  <tr key={op.operator_id} className="border-b border-zinc-900">
                    <td className="px-3 py-2 text-zinc-500 tabular-nums">{i + 1}</td>
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2">
                        <span className="w-2 h-2 rounded-full" style={{ background: op.color_hex }} />
                        {op.name}
                      </div>
                    </td>
                    <td className={cn(
                      "text-right px-3 py-2 tabular-nums font-bold",
                      op.gni_total >= 70 ? "text-emerald-400" :
                      op.gni_total >= 50 ? "text-amber-400" :
                      op.gni_total > 0 ? "text-red-400" : "text-zinc-600"
                    )}>{op.gni_total || "—"}</td>
                    <td className="text-right px-3 py-2 tabular-nums text-zinc-400">{op.n_facilities ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-4 border border-emerald-500/30 rounded-lg bg-emerald-500/5 p-3 text-xs text-zinc-300 leading-relaxed space-y-1">
            <div className="flex items-center gap-1.5 mb-1">
              <CheckCircle2 size={12} className="text-emerald-300" />
              <span className="font-semibold text-emerald-300 uppercase tracking-wide">What this app IS good at</span>
            </div>
            <ul className="space-y-1">
              <li>• <strong>Surfacing verbatim citizen quotes</strong> from 5 facilities with deep meeting-transcript coverage (PW Digital Gateway, Belmont, AWS Ashburn, Vantage Stafford, Digital Realty ACC7).</li>
              <li>• <strong>Showing what each county requires</strong> via 20 curated ordinance records w/ direct links to county code sections.</li>
              <li>• <strong>Pulling state policy</strong> — JLARC 2024, SCC GS-5 rate class, GA bills, PJM auction signals — all w/ verified primary sources.</li>
              <li>• <strong>Grounded chat (AskAtlas)</strong> — 174-document Vertex RAG corpus + per-county filtering.</li>
              <li>• <strong>Ordinance proactiveness scoring</strong> for all 20 curated counties via 10-axis rubric.</li>
            </ul>
            <div className="flex items-center gap-1.5 mt-2 mb-1">
              <AlertTriangle size={12} className="text-rose-300" />
              <span className="font-semibold text-rose-300 uppercase tracking-wide">What it is NOT</span>
            </div>
            <ul className="space-y-1">
              <li>• <strong>Not a comprehensive scorecard.</strong> Only 11 of {coverage?.total_facilities ?? "1027"} facilities have full GNI.</li>
              <li>• <strong>Not a sentiment poll.</strong> Concerns come from public-meeting speakers, who are self-selected.</li>
              <li>• <strong>Not a regulatory verdict.</strong> Proactiveness is benchmarked against advocacy + legislator rubrics, not law.</li>
            </ul>
          </div>

          <div className="mt-4 text-xs text-zinc-500 leading-relaxed">
            <div className="font-semibold text-zinc-400 mb-1">Source rubric</div>
            <div className="flex flex-wrap gap-2">
              <a href="https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline inline-flex items-center gap-0.5">JLARC 2024 <ExternalLink size={9}/></a>
              <a href="https://www.sierraclub.org/virginia/local-guidelines-data-centers" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline inline-flex items-center gap-0.5">Sierra Club VA <ExternalLink size={9}/></a>
              <a href="https://www.vaco.org/wp-content/uploads/2025/11/Loudoun-County-Data-VERY-SHORT-Center-Brief-Oct-20-2025.pdf" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline inline-flex items-center gap-0.5">VACo Loudoun Brief <ExternalLink size={9}/></a>
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}

function Weight({ label, desc, status, evidence, value, onChange }: {
  label: string;
  desc: string;
  status: "good" | "partial" | "weak";
  evidence: string;
  value: number;
  onChange: (v: number) => void;
}) {
  const statusStyle = {
    good: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
    partial: "bg-amber-500/20 text-amber-300 border-amber-500/40",
    weak: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  }[status];
  const statusLabel = { good: "good coverage", partial: "thin coverage", weak: "minimal data" }[status];
  return (
    <div>
      <div className="flex justify-between items-baseline gap-2 mb-1">
        <label className="text-sm font-semibold">{label}</label>
        <div className="flex items-center gap-2">
          <span className={`text-[9px] uppercase font-bold px-1.5 py-0.5 rounded border ${statusStyle}`}>{statusLabel}</span>
          <span className="text-orange-400 font-mono tabular-nums text-sm">{value}</span>
        </div>
      </div>
      <p className="text-xs text-zinc-400 mb-1">{desc}</p>
      <p className="text-[10px] text-zinc-500 mb-2 italic leading-relaxed">{evidence}</p>
      <Slider.Root
        className="relative flex items-center select-none touch-none w-full h-4"
        value={[value]}
        min={0} max={100} step={1}
        onValueChange={(v) => onChange(v[0])}
      >
        <Slider.Track className="bg-zinc-700 relative grow rounded-full h-1.5">
          <Slider.Range className="absolute bg-orange-500 rounded-full h-full" />
        </Slider.Track>
        <Slider.Thumb className="block w-4 h-4 bg-white rounded-full shadow focus:outline-none hover:scale-110 transition-transform" />
      </Slider.Root>
    </div>
  );
}
