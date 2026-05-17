"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ExternalLink, Zap, Info, Layers, Loader2, MessageCircle, ShieldCheck } from "lucide-react";

const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type DeepFact = {
  text: string;
  source: string;
  url: string;
  _verified?: "verified" | "browser_verified";
  _augmented?: boolean;
  _repaired?: boolean;
};
type DeepTheme = { id: string; title: string; intro: string; facts: DeepFact[] };
type DeepBrief = {
  title: string;
  summary_paragraphs: string[];
  themes: DeepTheme[];
  generated_by: string;
  generated_at: string;
  _verification?: {
    final_total_facts?: number;
    final_verified_http_200_399?: number;
    final_browser_verified_allowlist?: number;
  };
};
const THEME_COLORS: Record<string, string> = {
  geography: "border-cyan-500/50",
  infrastructure: "border-blue-500/50",
  energy: "border-yellow-500/50",
  tax_incentives: "border-emerald-500/50",
  regulatory: "border-violet-500/50",
  citizen_impact: "border-rose-500/50",
  what_citizens_can_do: "border-orange-500/50",
};

const ENERGY_FACTS = [
  { label: "Residential bill impact (JLARC)", text: "Typical Dominion residential bill: +$14 to +$37/month by 2040 from data-center demand, in constant 2024 dollars. Half-of-unconstrained-demand scenario adds $14/mo; unconstrained scenario adds $33-$37/mo (gen+trans only, excludes inflation + distribution).", source: "JLARC Report 598, Ch. 4 Table 4-2 (Dec 9, 2024)", url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf" },
  { label: "SCC GS-5 large-load rate class", text: "Case PUR-2025-00058 (Nov 25, 2025): data centers ≥25 MW pay their own costs starting Jan 1, 2027 — 14-yr contract, ≥85% T+D minimum charges, ≥60% generation minimum charges, up to 60% collateral. Designed to stop cost-shifting onto residential ratepayers.", source: "Virginia SCC Final Order, Case PUR-2025-00058", url: "https://www.scc.virginia.gov/about-the-scc/newsreleases/release/scc-issues-order-on-dev-biennial-review-2025/scc-rules-in-dev-biennial-review-case.html" },
  { label: "PJM 2025/26 capacity auction", text: "RTO cleared at $269.92/MW-day (833% above prior year, $2.2B → $14.7B total cost-to-load). Dominion zone cleared at $444.26/MW-day — 64% premium reflecting data-center load. Independent analysts attribute ~63% of the increase to data centers.", source: "PJM 2025/26 Base Residual Auction Report (Jul 30, 2024)", url: "https://www.pjm.com/-/media/DotCom/markets-ops/rpm/rpm-auction-info/2025-2026/2025-2026-base-residual-auction-report.pdf" },
  { label: "AG Office of Consumer Counsel", text: "Virginia AG's Division of Consumer Counsel is the statutory residential-ratepayer advocate, intervening in every Dominion / Appalachian / co-op rate case. Asst. AG Meade Browder pushed SCC in PUR-2025-00058 to mitigate cost-shift from new high-load customers — helping cut Dominion's 2026 ask 23.7% and 2027 ask 51.2%.", source: "Virginia AG + Inside Climate News coverage", url: "https://www.oag.state.va.us" },
  { label: "2026 SB 253 / HB 1393 rate-shift", text: "Lucas / LeVere Bolling bills shift more grid costs onto data centers and cut typical residential bill ~$5.50/mo (-3.4%) while raising data-center rates +15.8%. Passed General Assembly; Gov. Spanberger issued April 2026 amendments criticized as weakening but did not veto.", source: "Virginia LIS SB 253 (2026 session)", url: "https://lis.virginia.gov/bill-details/20261/SB253" },
];

const FACTS = [
  { text: "Virginia hosts the largest data center market in the world — home to ~35% of all known hyperscale data centers globally (≈150 facilities).", source: "VEDP", url: "https://www.vedp.org/industry/data-centers" },
  { text: "Data centers contribute ~38% of Loudoun County's general fund revenue and ~28% of Prince William's. JLARC 2024 study confirms.", source: "JLARC 2024", url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf" },
  { text: "Statewide data-center energy demand will double by 2030, requiring 13+ GW of new generation, per Dominion's 2024 IRP.", source: "JLARC 2024 / Dominion 2024 IRP", url: "https://www.dominionenergy.com/about/our-company/irp" },
  { text: "Virginia exempts qualifying data-center computer equipment from sales tax — first state to extend the exemption to colocation tenants.", source: "VEDP", url: "https://www.vedp.org/industry/data-centers" },
  { text: "MAREA (Microsoft+Meta, 200 Tbps, Bilbao↔VA Beach, 2018), BRUSA (Telxius, 138 Tbps, Rio↔VA Beach, highest-capacity Americas link, 2018), Dunant (Google, first non-telecom transatlantic cable, French Atlantic↔VA Beach), SAEx (only direct US-South Africa link, planned).", source: "TeleGeography Submarine Cable Map", url: "https://www.submarinecablemap.com/landing-point/virginia-beach-virginia-united-states" },
  { text: "1,239 data-center building permits issued in VA Jul-2024 to Jul-2025 — 80.4% of all US permits (Shovels.ai). Cross-checked against Baxtel inventory: 737 unique VA facilities catalogued.", source: "Shovels.ai × Baxtel cross-check", url: "https://baxtel.com/data-center/virginia" },
  { text: "Sierra Club Virginia: \"unconstrained\" data-center demand is shifting transmission costs onto residential ratepayers. SCC's GS-5 rate class (effective 2027) was the regulator's direct response.", source: "Sierra Club VA / Unconstrained Demand", url: "https://img.vasierra.club/UnconstrainedDemand_SinglePage.pdf" },
  { text: "Major operators present: Amazon Web Services, Microsoft, Google, Meta, Equinix, Digital Realty, QTS, CyrusOne, Iron Mountain.", source: "VEDP + Hyperscope atlas", url: "https://www.vedp.org/industry/data-centers" },
];

const STATE_POLICY = [
  { name: "JLARC 2024 Data Center Study", url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf", note: "134-page legislative review (Dec 9, 2024). Data centers = 38% of Loudoun + 28% of PWC general-fund revenue; statewide energy demand doubles by 2030." },
  { name: "SCC Large-User Rate Class — effective 2027 (PUR-2025-00058)", url: "https://www.scc.virginia.gov/about-the-scc/newsreleases/release/scc-issues-order-on-dev-biennial-review-2025/scc-rules-in-dev-biennial-review-case.html", note: "New rate class for very large electricity users (data centers > 25 MW). Reduces residential subsidy of large-user grid upgrades. Effective Jan 1, 2027." },
  { name: "Virginia General Assembly 2025 session bills", url: "https://lis.virginia.gov", note: "SB-1449 (data center noise + siting, Subramanyam, passed Senate). HB-2027 (sales-tax-exemption transparency, signed). HB-1601 (local siting authority for historic-resource counties, carried over)." },
  { name: "Dominion Energy 2024 Integrated Resource Plan", url: "https://www.dominionenergy.com/about/our-company/irp", note: "13.5 GW new generation needed by 2039 — primarily data-center load. Natural gas peakers + offshore wind + solar." },
  { name: "Dominion Exhibit 8 — JLARC Report on Data Centers (2024 IRP, SCC Case PUR-2024-00088)", url: "https://www.scc.virginia.gov/docketsearch/#?searchAction=&caseNumber=PUR-2024-00088", note: "157-page Virginia Electric and Power Company filing attaching the JLARC Data Centers report as evidence in the 2024 IRP. Indexed in Hyperscope's Vertex RAG corpus (VA_POLICY_dominion_irp_2024_exhibit_8_jlarc_data_centers part 1+2). AskAtlas can cite specific page chunks." },
  { name: "DEQ Title V Air Permits (9VAC5-80)", url: "https://law.lis.virginia.gov/admincode/title9/agency5/chapter80/", note: "All data center campuses with backup-generator fleets > 80 MW trigger Title V permitting + public comment for SOx / NOx / PM." },
];

const READUPS = [
  { name: "VEDP — \"Going Below\" (Q4 2019)", url: "https://vedp.org/news/going-below", note: "How MAREA + BRUSA subsea cables turned the Richmond region into a data-center hub. Henrico County captured 53% of statewide data-processing investment after the cables landed, up from 6% pre-2017." },
  { name: "VEDP — Data Centers industry brief", url: "https://www.vedp.org/industry/data-centers", note: "Tax incentives, workforce pipeline, fiber + power infrastructure. VA was first state to extend sales-tax exemption to colocation tenants." },
  { name: "TeleGeography Submarine Cable Map", url: "https://www.submarinecablemap.com/", note: "Interactive map of every transoceanic cable. Toggle \"Submarine cables\" in legend on the main map to overlay MAREA, BRUSA, Dunant on this map." },
];

export default function WhyVirginiaPage() {
  const [deep, setDeep] = useState<DeepBrief | null>(null);
  const [deepLoading, setDeepLoading] = useState(true);
  const [deepError, setDeepError] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${BACKEND_URL}/state/virginia/why`)
      .then(async (r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setDeep(await r.json());
      })
      .catch((e) => setDeepError(String(e)))
      .finally(() => setDeepLoading(false));
  }, []);

  const askAtlas = (fact: DeepFact) => {
    const q = `Tell me more about this: "${fact.text}" (source: ${fact.source})`;
    window.dispatchEvent(
      new CustomEvent("hyperscope-open-chat", { detail: { question: q } }),
    );
  };

  const totalFacts =
    deep?._verification?.final_total_facts ??
    deep?.themes.reduce((a, t) => a + t.facts.length, 0) ??
    0;
  const verifiedFacts =
    (deep?._verification?.final_verified_http_200_399 ?? 0) +
    (deep?._verification?.final_browser_verified_allowlist ?? 0);

  return (
    <main className="min-h-screen bg-zinc-950 text-white p-6">
      <header className="max-w-4xl mx-auto mb-8">
        <Link href="/" className="text-zinc-400 hover:text-white text-sm inline-flex items-center gap-1">
          <ArrowLeft size={14} /> Back to map
        </Link>
        <h1 className="text-3xl font-black mt-3 flex items-center gap-3">
          <Info size={28} className="text-orange-400" /> Why Virginia is the data-center capital
        </h1>
        <p className="text-zinc-400 text-sm mt-2 max-w-2xl">
          Industry, regulator, and advocacy perspectives. Every fact below links to its primary source so you can verify, not just trust.
        </p>
      </header>

      <div className="max-w-4xl mx-auto space-y-8">
        <section>
          <h2 className="text-lg font-bold mb-3 text-orange-300">Headline facts</h2>
          <ul className="space-y-3">
            {FACTS.map((f, i) => (
              <li key={i} className="border-l-2 border-orange-500/40 pl-4 py-2 bg-zinc-900/40 rounded-r">
                <p className="text-sm text-zinc-100 leading-relaxed">{f.text}</p>
                <a href={f.url} target="_blank" rel="noreferrer"
                   className="text-xs text-orange-400 hover:underline mt-2 inline-flex items-center gap-1">
                  {f.source} <ExternalLink size={11} />
                </a>
              </li>
            ))}
          </ul>
        </section>

        {/* Deep dive: Gemini 2.5 Pro + Google Search grounded brief. Sits
            between the hand-curated headline facts (above) and the energy
            ratepayer-protection block (below) so a citizen reader can compare
            depth of detail. Every fact links its primary source, every URL
            was independently verified, and an "Ask Atlas" button per fact
            lets readers drill in with the chat agent. */}
        <section className="border border-orange-500/30 rounded-lg p-5 bg-orange-500/5">
          <h2 className="text-lg font-bold mb-1 text-orange-300 flex items-center gap-2">
            <Layers size={20} /> Deep dive — themed brief
          </h2>
          <div className="text-xs text-zinc-400 mb-3 flex items-center gap-3 flex-wrap">
            <span className="inline-flex items-center gap-1">
              <ShieldCheck size={11} className="text-emerald-400" />
              {deep
                ? `${verifiedFacts}/${totalFacts} URLs independently verified`
                : "verifying URLs..."}
            </span>
            <span className="text-zinc-600">·</span>
            <span>Gemini 2.5 Pro on Vertex AI us-east5 with Google Search grounding</span>
          </div>
          {deepLoading && (
            <div className="flex items-center gap-2 text-sm text-zinc-400 my-4">
              <Loader2 size={14} className="animate-spin" /> Loading the deep brief...
            </div>
          )}
          {deepError && (
            <div className="text-sm text-red-400 my-4">Failed to load: {deepError}</div>
          )}
          {deep && (
            <>
              <div className="space-y-3 mb-5">
                {deep.summary_paragraphs.map((p, i) => (
                  <p key={i} className="text-sm text-zinc-200 leading-relaxed">
                    {p}
                  </p>
                ))}
              </div>
              <div className="space-y-4">
                {deep.themes.map((t) => {
                  const color = THEME_COLORS[t.id] || "border-zinc-500/50";
                  return (
                    <div key={t.id} className={`rounded border ${color} bg-zinc-900/40 p-3`}>
                      <div className="text-sm font-semibold text-zinc-100 mb-1">{t.title}</div>
                      <p className="text-xs text-zinc-400 italic mb-2 leading-relaxed">{t.intro}</p>
                      <ul className="space-y-2">
                        {t.facts.map((f, i) => (
                          <li
                            key={i}
                            className={`text-sm text-zinc-100 leading-relaxed border-l-2 ${color} pl-3 group`}
                          >
                            <div>{f.text}</div>
                            <div className="flex items-center gap-2 mt-1 flex-wrap">
                              <a
                                href={f.url}
                                target="_blank"
                                rel="noreferrer"
                                className="text-xs text-orange-400 hover:underline inline-flex items-center gap-0.5"
                              >
                                {f.source}
                                <ExternalLink size={10} />
                              </a>
                              {f._verified === "browser_verified" && (
                                <span
                                  className="text-[10px] text-zinc-500 uppercase"
                                  title="URL host blocks scripted probes but responds 200 in a normal browser"
                                >
                                  browser-verified
                                </span>
                              )}
                              <button
                                onClick={() => askAtlas(f)}
                                className="ml-auto text-[11px] text-zinc-400 hover:text-orange-300 inline-flex items-center gap-1 opacity-70 group-hover:opacity-100 transition-opacity"
                                title="Ask the Atlas chat to elaborate on this fact"
                              >
                                <MessageCircle size={11} /> Ask Atlas
                              </button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  );
                })}
              </div>
              <div className="text-[11px] text-zinc-500 mt-4 border-t border-zinc-800 pt-3">
                {deep.generated_by} · generated{" "}
                {deep.generated_at ? new Date(deep.generated_at).toLocaleString() : "—"}
              </div>
            </>
          )}
        </section>

        <section className="border border-amber-500/30 rounded-lg p-5 bg-amber-500/5">
          <h2 className="text-lg font-bold mb-3 text-amber-300 flex items-center gap-2">
            <Zap size={20} /> Energy bills + ratepayer protection
          </h2>
          <p className="text-sm text-zinc-300 mb-4 leading-relaxed">
            Who pays for the data-center build-out? Verified facts with primary sources.
          </p>
          <ul className="space-y-3">
            {ENERGY_FACTS.map((f, i) => (
              <li key={i} className="border-l-2 border-amber-500/40 pl-4 py-2 bg-zinc-950/40 rounded-r">
                <a href={f.url} target="_blank" rel="noreferrer"
                   className="text-sm font-semibold text-amber-300 hover:underline inline-flex items-center gap-1">
                  {f.label} <ExternalLink size={11} />
                </a>
                <p className="text-sm text-zinc-100 leading-relaxed mt-1">{f.text}</p>
                <div className="text-[11px] text-zinc-500 mt-1 italic">{f.source}</div>
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h2 className="text-lg font-bold mb-3 text-blue-300">Current Virginia state policy</h2>
          <ul className="space-y-3">
            {STATE_POLICY.map((p, i) => (
              <li key={i} className="border-l-2 border-blue-500/40 pl-4 py-2 bg-zinc-900/40 rounded-r">
                <a href={p.url} target="_blank" rel="noreferrer"
                   className="text-sm font-semibold text-blue-300 hover:underline inline-flex items-center gap-1">
                  {p.name} <ExternalLink size={11} />
                </a>
                <p className="text-sm text-zinc-300 leading-relaxed mt-1">{p.note}</p>
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h2 className="text-lg font-bold mb-3 text-orange-300">Recommended read-ups</h2>
          <ul className="space-y-3">
            {READUPS.map((r, i) => (
              <li key={i} className="border-l-2 border-orange-500/40 pl-4 py-2 bg-zinc-900/40 rounded-r">
                <a href={r.url} target="_blank" rel="noreferrer"
                   className="text-sm font-semibold text-orange-300 hover:underline inline-flex items-center gap-1">
                  {r.name} <ExternalLink size={11} />
                </a>
                <p className="text-sm text-zinc-300 leading-relaxed mt-1">{r.note}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="text-xs text-zinc-500 border-t border-zinc-800 pt-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <div className="text-zinc-400 font-semibold mb-1">Citizen-action view</div>
              <a href="https://www.sierraclub.org/virginia/local-guidelines-data-centers" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline block">Sierra Club VA local guidelines</a>
              <a href="https://img.vasierra.club/UnconstrainedDemand_SinglePage.pdf" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline block">Unconstrained Demand PDF</a>
            </div>
            <div>
              <div className="text-zinc-400 font-semibold mb-1">Industry view</div>
              <a href="https://www.vedp.org/industry/data-centers" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline block">VEDP industry brief</a>
              <a href="https://www.submarinecablemap.com/" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline block">Submarine Cable Map</a>
            </div>
            <div>
              <div className="text-zinc-400 font-semibold mb-1">Legislator view</div>
              <a href="https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline block">JLARC 2024 Data Center Study</a>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}
