"use client";
import { useState } from "react";
import { ChevronDown, ChevronUp, ExternalLink, Info, Zap } from "lucide-react";

// Citizen-facing energy + ratepayer-protection facts. Each cites a primary
// regulatory or legislative source. Surfaced inside the WhyVirginia expanded
// card so a resident can answer "who pays for the data-center build-out?"
// without leaving the map. Mirrors backend/data/energy_ratepayer.json.
const ENERGY_FACTS = [
  {
    label: "Residential bill impact (JLARC)",
    text: "Typical Dominion residential bill: +$14 to +$37/month by 2040 from data-center demand, in constant 2024 dollars. Half-of-unconstrained-demand scenario adds $14/mo; unconstrained scenario adds $33-$37/mo (gen+trans only, excludes inflation + distribution).",
    source: "JLARC Report 598, Ch. 4 Table 4-2 (Dec 9, 2024)",
    url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf",
  },
  {
    label: "SCC GS-5 large-load rate class",
    text: "Case PUR-2025-00058 (Nov 25, 2025): data centers >=25 MW pay their own costs starting Jan 1, 2027 -- 14-yr contract, >=85% T+D minimum charges, >=60% generation minimum charges, up to 60% collateral. Designed to stop cost-shifting onto residential ratepayers.",
    source: "Virginia SCC Final Order, Case PUR-2025-00058",
    url: "https://www.scc.virginia.gov/about-the-scc/newsreleases/release/scc-issues-order-on-dev-biennial-review-2025/scc-rules-in-dev-biennial-review-case.html",
  },
  {
    label: "PJM 2025/26 capacity auction",
    text: "RTO cleared at $269.92/MW-day (833% above prior year, $2.2B -> $14.7B total cost-to-load). Dominion zone cleared at $444.26/MW-day -- 64% premium reflecting data-center load. Independent analysts attribute ~63% of the increase to data centers.",
    source: "PJM 2025/26 Base Residual Auction Report (Jul 30, 2024)",
    url: "https://www.pjm.com/-/media/DotCom/markets-ops/rpm/rpm-auction-info/2025-2026/2025-2026-base-residual-auction-report.pdf",
  },
  {
    label: "AG Office of Consumer Counsel",
    text: "Virginia AG's Division of Consumer Counsel is the statutory residential-ratepayer advocate, intervening in every Dominion / Appalachian / co-op rate case. Asst. AG Meade Browder pushed SCC in PUR-2025-00058 to mitigate cost-shift from new high-load customers -- helping cut Dominion's 2026 ask 23.7% and 2027 ask 51.2%.",
    source: "Virginia AG + Inside Climate News coverage",
    url: "https://www.oag.state.va.us",
  },
  {
    label: "2026 SB 253 / HB 1393 rate-shift",
    text: "Lucas / LeVere Bolling bills shift more grid costs onto data centers and cut typical residential bill ~$5.50/mo (-3.4%) while raising data-center rates +15.8%. Passed General Assembly; Gov. Spanberger issued April 2026 amendments criticized as weakening but did not veto.",
    source: "Virginia LIS SB 253 (2026 session)",
    url: "https://lis.virginia.gov/bill-details/20261/SB253",
  },
];

// Multi-source brief. Each bullet cites its primary public source so a citizen
// reader can verify any claim independently. VEDP frames the industry side;
// JLARC + Sierra Club frame the public-interest side. Together they give a
// balanced "why" without privileging the operator narrative.
const FACTS = [
  {
    text: "Virginia hosts the largest data center market in the world — home to ~35% of all known hyperscale data centers globally (≈150 facilities).",
    source: "VEDP",
    url: "https://www.vedp.org/industry/data-centers",
  },
  {
    text: "Data centers contribute ~38% of Loudoun County's general fund revenue and ~28% of Prince William's. JLARC 2024 study confirms.",
    source: "JLARC 2024",
    url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf",
  },
  {
    text: "Statewide data-center energy demand will double by 2030, requiring 13+ GW of new generation, per Dominion's 2024 IRP.",
    source: "JLARC 2024 / Dominion 2024 IRP",
    url: "https://www.dominionenergy.com/about/our-company/irp",
  },
  {
    text: "Virginia exempts qualifying data-center computer equipment from sales tax — first state to extend the exemption to colocation tenants.",
    source: "VEDP",
    url: "https://www.vedp.org/industry/data-centers",
  },
  {
    text: "MAREA (Microsoft+Meta, 200 Tbps, Bilbao↔VA Beach, 2018), BRUSA (Telxius, 138 Tbps, Rio↔VA Beach, highest-capacity Americas link, 2018), Dunant (Google, first non-telecom transatlantic cable, French Atlantic↔VA Beach), SAEx (only direct US-South Africa link, planned).",
    source: "TeleGeography Submarine Cable Map",
    url: "https://www.submarinecablemap.com/landing-point/virginia-beach-virginia-united-states",
  },
  {
    text: "JLARC: a typical Dominion residential customer's bill will rise $14 to $37/month by 2040 in constant 2024 dollars from data-center demand (1,000 kWh/mo, gen+trans charges only, excludes inflation + distribution).",
    source: "JLARC Report 598 Ch.4 Table 4-2",
    url: "https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf",
  },
  {
    text: "SCC Final Order in Case PUR-2025-00058 (Nov 25 2025) created a new 'GS-5' rate class for customers ≥25 MW. Starting Jan 1 2027, data centers must sign 14-year contracts and pay ≥85% of their transmission+distribution demand and ≥60% of generation demand regardless of usage. Designed to stop cost-shifting onto residential bills.",
    source: "Virginia SCC PUR-2025-00058",
    url: "https://www.scc.virginia.gov/about-the-scc/newsreleases/release/scc-issues-order-on-dev-biennial-review-2025/scc-rules-in-dev-biennial-review-case.html",
  },
  {
    text: "PJM's 2025/26 capacity auction cleared at a record $269.92/MW-day RTO-wide (833% above prior year), and the Dominion zone -- where Virginia's data centers concentrate -- cleared at $444.26/MW-day, a 64% premium. Independent analysts attribute ~63% of the price jump to data-center demand.",
    source: "PJM 2025/26 Base Residual Auction Report",
    url: "https://www.pjm.com/-/media/DotCom/markets-ops/rpm/rpm-auction-info/2025-2026/2025-2026-base-residual-auction-report.pdf",
  },
  {
    text: "2026 GA SB 253 (Lucas) / HB 1393 (LeVere Bolling) would shift more grid costs onto data centers and cut typical residential bills ~$5.50/mo (-3.4%), with data-center rates +15.8%. Passed General Assembly; Gov. Spanberger issued April 2026 amendments criticized as weakening but did not veto.",
    source: "Virginia LIS SB 253 / Virginia Mercury",
    url: "https://lis.virginia.gov/bill-details/20261/SB253",
  },
  {
    text: "Sierra Club Virginia: \"unconstrained\" data-center demand is shifting transmission costs onto residential ratepayers. SCC's GS-5 rate class (effective 2027) was the regulator's direct response.",
    source: "Sierra Club VA / Unconstrained Demand",
    url: "https://img.vasierra.club/UnconstrainedDemand_SinglePage.pdf",
  },
  {
    text: "1,239 data-center building permits issued in VA Jul-2024 to Jul-2025 — 80.4% of all US permits (Shovels.ai). Cross-checked against Baxtel inventory: 737 unique VA facilities catalogued. Shovels counts permit applications; Baxtel counts unique facilities — both confirm VA dominance.",
    source: "Shovels.ai × Baxtel cross-check",
    url: "https://baxtel.com/data-center/virginia",
  },
  {
    text: "Major operators present: Amazon Web Services, Microsoft, Google, Meta, Equinix, Digital Realty, QTS, CyrusOne, Iron Mountain.",
    source: "VEDP + Hyperscope atlas",
    url: "https://www.vedp.org/industry/data-centers",
  },
];

export default function WhyVirginia() {
  const [open, setOpen] = useState(false);
  return (
    <div className="pointer-events-auto">
      <button
        onClick={() => setOpen((v) => !v)}
        className="text-xs px-2 py-1 rounded border border-orange-500/40 bg-orange-500/10 text-orange-200 hover:bg-orange-500/20 transition-colors inline-flex items-center gap-1"
        title="Why is Virginia the data center capital?"
      >
        <Info size={12} /> Why Virginia? {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>
      {open && (
        <div className="fixed right-5 top-16 z-50 w-[440px] max-w-[92vw] max-h-[80vh] overflow-y-auto border border-orange-500/40 rounded-lg bg-zinc-950/98 backdrop-blur-md p-4 shadow-2xl">
          <div className="flex items-baseline justify-between mb-2">
            <h3 className="text-sm font-bold text-orange-300">Why Virginia is the data-center capital</h3>
            <span className="text-[10px] text-zinc-500">multi-source</span>
          </div>
          <p className="text-[11px] text-zinc-400 mb-3 leading-relaxed">
            Industry, regulator, and advocacy perspectives. Click each source to read the original.
          </p>
          <ul className="space-y-2 max-h-[60vh] overflow-y-auto pr-1">
            {FACTS.map((f, i) => (
              <li key={i} className="text-xs text-zinc-100 leading-relaxed border-l-2 border-orange-500/40 pl-2">
                {f.text}
                <a href={f.url} target="_blank" rel="noreferrer"
                   className="text-[10px] text-orange-400 hover:underline ml-1 inline-flex items-center gap-0.5">
                  {f.source} <ExternalLink size={9} />
                </a>
              </li>
            ))}
          </ul>

          <div className="mt-3 pt-2 border-t border-zinc-800">
            <div className="text-[11px] uppercase text-orange-300 font-semibold mb-1">Current Virginia state policy</div>
            <ul className="space-y-1.5 text-[11px] text-zinc-300 leading-relaxed mb-3">
              <li className="border-l-2 border-blue-500/40 pl-2">
                <a href="https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf" target="_blank" rel="noreferrer" className="text-blue-300 hover:underline font-medium inline-flex items-center gap-0.5">
                  JLARC 2024 Data Center Study <ExternalLink size={9} />
                </a>
                <div className="text-zinc-400 mt-0.5">
                  134-page legislative review (Dec 9, 2024). Found data centers contribute 38% of Loudoun and 28% of Prince William general-fund revenue; statewide energy demand will double by 2030.
                </div>
              </li>
              <li className="border-l-2 border-blue-500/40 pl-2">
                <a href="https://www.scc.virginia.gov/docketsearch/#?searchAction=&caseNumber=PUR-2024-00046" target="_blank" rel="noreferrer" className="text-blue-300 hover:underline font-medium inline-flex items-center gap-0.5">
                  SCC Large-User Rate Class — effective 2027 <ExternalLink size={9} />
                </a>
                <div className="text-zinc-400 mt-0.5">
                  Virginia State Corporation Commission approved a new rate class for very large electricity users (data centers &gt; 25 MW). Reduces residential subsidy of large-user grid upgrades. Takes effect Jan 1, 2027.
                </div>
              </li>
              <li className="border-l-2 border-blue-500/40 pl-2">
                <a href="https://lis.virginia.gov" target="_blank" rel="noreferrer" className="text-blue-300 hover:underline font-medium inline-flex items-center gap-0.5">
                  Virginia General Assembly 2025 session bills <ExternalLink size={9} />
                </a>
                <div className="text-zinc-400 mt-0.5">
                  SB-1449 (data center noise + siting standards, Subramanyam, passed Senate). HB-2027 (sales-tax-exemption transparency, signed by Governor). HB-1601 (local siting authority for historic-resource counties, carried over).
                </div>
              </li>
              <li className="border-l-2 border-blue-500/40 pl-2">
                <a href="https://www.dominionenergy.com/about/our-company/irp" target="_blank" rel="noreferrer" className="text-blue-300 hover:underline font-medium inline-flex items-center gap-0.5">
                  Dominion Energy 2024 Integrated Resource Plan <ExternalLink size={9} />
                </a>
                <div className="text-zinc-400 mt-0.5">
                  Dominion's 15-year resource plan to SCC projects 13.5 GW of new generation needed by 2039 — primarily data-center load growth. Includes natural gas peakers + offshore wind + utility-scale solar.
                </div>
              </li>
              <li className="border-l-2 border-blue-500/40 pl-2">
                <a href="https://law.lis.virginia.gov/admincode/title9/agency5/chapter80/" target="_blank" rel="noreferrer" className="text-blue-300 hover:underline font-medium inline-flex items-center gap-0.5">
                  DEQ Title V Air Permits (9VAC5-80) <ExternalLink size={9} />
                </a>
                <div className="text-zinc-400 mt-0.5">
                  All data center campuses with backup-generator fleets &gt; 80 MW trigger Title V permitting + public comment for SOx / NOx / PM. State enforcement of federal Clean Air Act.
                </div>
              </li>
            </ul>

            {/* Energy + ratepayer protection sub-section. Citizen-facing answer
                to "what's being done about my electric bill?" — pairs JLARC
                residential bill projections with SCC GS-5, AG Consumer Counsel,
                PJM signals, and 2026 SB 253 / HB 1393. */}
            <div className="mt-3 mb-3 rounded border border-amber-500/30 bg-amber-500/5 p-2">
              <div className="flex items-center gap-1 text-[11px] uppercase text-amber-300 font-semibold mb-1">
                <Zap size={11} /> Energy bills + ratepayer protection
              </div>
              <p className="text-[10px] text-zinc-400 mb-2 leading-relaxed">
                Citizen-facing: who pays for the data-center build-out? Verified facts with primary sources.
              </p>
              <ul className="space-y-2 text-[11px] text-zinc-200 leading-relaxed">
                {ENERGY_FACTS.map((f, i) => (
                  <li key={i} className="border-l-2 border-amber-500/40 pl-2">
                    <a href={f.url} target="_blank" rel="noreferrer"
                       className="text-amber-300 hover:underline font-medium inline-flex items-center gap-0.5">
                      {f.label} <ExternalLink size={9} />
                    </a>
                    <div className="text-zinc-400 mt-0.5">{f.text}</div>
                    <div className="text-[10px] text-zinc-500 mt-0.5 italic">{f.source}</div>
                  </li>
                ))}
              </ul>
            </div>

            <div className="text-[10px] uppercase text-orange-300 font-semibold mb-1">Recommended read-ups</div>
            <ul className="space-y-1.5 text-[11px] text-zinc-300 leading-relaxed">
              <li>
                <a href="https://vedp.org/news/going-below" target="_blank" rel="noreferrer" className="text-orange-300 hover:underline font-medium inline-flex items-center gap-0.5">
                  VEDP — &ldquo;Going Below&rdquo; (Q4 2019) <ExternalLink size={9} />
                </a>
                <div className="text-zinc-400 mt-0.5">
                  Why MAREA + BRUSA subsea cables in Virginia Beach turned the Richmond region into a data-center hub. Henrico County captured 53% of statewide data-processing investment after the cables landed, up from 6% pre-2017.
                </div>
              </li>
              <li>
                <a href="https://www.vedp.org/industry/data-centers" target="_blank" rel="noreferrer" className="text-orange-300 hover:underline font-medium inline-flex items-center gap-0.5">
                  VEDP — Data Centers industry brief <ExternalLink size={9} />
                </a>
                <div className="text-zinc-400 mt-0.5">
                  Tax incentives, workforce pipeline, fiber + power infrastructure. Virginia was the first state to extend the sales-tax exemption to colocation tenants.
                </div>
              </li>
              <li>
                <a href="https://www.submarinecablemap.com/" target="_blank" rel="noreferrer" className="text-orange-300 hover:underline font-medium inline-flex items-center gap-0.5">
                  TeleGeography Submarine Cable Map <ExternalLink size={9} />
                </a>
                <div className="text-zinc-400 mt-0.5">
                  Interactive map of every transoceanic cable on the planet. Toggle &ldquo;Submarine cables&rdquo; in the legend to overlay MAREA, BRUSA, Dunant on this map.
                </div>
              </li>
            </ul>
          </div>
          <div className="text-[10px] text-zinc-500 mt-3 pt-2 border-t border-zinc-800 space-y-1">
            <div>
              Citizen-action view: <a href="https://www.sierraclub.org/virginia/local-guidelines-data-centers" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline">Sierra Club VA local guidelines</a>
              {" · "}<a href="https://img.vasierra.club/UnconstrainedDemand_SinglePage.pdf" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline">Unconstrained Demand PDF</a>
            </div>
            <div>
              Industry view: <a href="https://www.vedp.org/industry/data-centers" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline">VEDP industry brief</a>
              {" · "}<a href="https://www.submarinecablemap.com/" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline">Submarine Cable Map</a>
            </div>
            <div>
              Legislator view: <a href="https://jlarc.virginia.gov/pdfs/reports/Rpt598.pdf" target="_blank" rel="noreferrer" className="text-orange-400 hover:underline">JLARC 2024 Data Center Study</a>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
