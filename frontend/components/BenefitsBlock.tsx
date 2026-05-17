"use client";
import { ExternalLink, ShieldCheck } from "lucide-react";
import type { Mitigation } from "@/lib/api";
import {
  estimateTaxShare, estimateTaxSharePct, estimateCapex,
  estimateConstructionJobs, estimateOpsJobs, estimateAnnualWaterGal,
  fmtUSDCompact, fmtGalCompact,
} from "@/lib/costBenefit";
import ProvenanceBadge from "./ProvenanceBadge";

type CountySnapshot = {
  approx_mw: number;
  tax_revenue_recent_annual_usd: number;
};

export default function BenefitsBlock({
  facilityMw,
  countyName,
  county,
  mitigations,
}: {
  facilityMw: number | null;
  countyName: string;
  county: CountySnapshot | null;
  mitigations: Mitigation[];
}) {
  const taxShare = county ? estimateTaxShare(facilityMw, county.approx_mw, county.tax_revenue_recent_annual_usd) : 0;
  const taxPct = county ? estimateTaxSharePct(facilityMw, county.approx_mw) : 0;
  const capex = estimateCapex(facilityMw);
  const constructionJobs = estimateConstructionJobs(facilityMw);
  const opsJobs = estimateOpsJobs(facilityMw);
  const annualWater = estimateAnnualWaterGal(facilityMw);

  return (
    <section className="mt-4 space-y-3">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <EstimatedColumn
          countyName={countyName}
          taxShare={taxShare}
          taxPct={taxPct}
          capex={capex}
          constructionJobs={constructionJobs}
          opsJobs={opsJobs}
          annualWater={annualWater}
        />
        <CommittedColumn mitigations={mitigations} />
      </div>
    </section>
  );
}

function EstimatedColumn({ countyName, taxShare, taxPct, capex, constructionJobs, opsJobs, annualWater }: {
  countyName: string;
  taxShare: number;
  taxPct: number;
  capex: number;
  constructionJobs: number;
  opsJobs: number;
  annualWater: number;
}) {
  return (
    <div className="border border-zinc-800 rounded-lg p-3 bg-zinc-900/40">
      <div className="flex items-center justify-between mb-2">
        <div className="text-xs uppercase tracking-wider text-zinc-400 font-semibold">Estimated benefits</div>
        <span className="text-[9px] uppercase px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400">
          industry comp
        </span>
      </div>
      <ul className="space-y-2 text-sm">
        <Row
          label={`Annual property tax → ${countyName}`}
          value={fmtUSDCompact(taxShare)}
          sub={taxPct > 0 ? `~${taxPct.toFixed(1)}% of county DC tax base` : "no county data"}
        />
        <Row label="Capital investment" value={fmtUSDCompact(capex)} sub="$10M / MW (JLL median)" />
        <Row label="Construction jobs (peak)" value={String(constructionJobs)} sub="1.5 / MW" />
        <Row label="Ongoing ops jobs" value={String(opsJobs)} sub="0.05 / MW (JLARC 2024)" />
        <Row label="Annual water" value={fmtGalCompact(annualWater)} sub="3.5M gal/yr/MW industry avg" />
      </ul>
      <div className="text-[10px] text-zinc-500 mt-2 leading-relaxed">
        Estimates based on industry-comp coefficients applied to facility MW. Not facility-specific
        until verified via operator filings (see Committed column).
      </div>
    </div>
  );
}

function CommittedColumn({ mitigations }: { mitigations: Mitigation[] }) {
  return (
    <div className="border border-emerald-500/30 rounded-lg p-3 bg-emerald-500/5">
      <div className="flex items-center justify-between mb-2">
        <div className="text-xs uppercase tracking-wider text-emerald-300 font-semibold inline-flex items-center gap-1">
          <ShieldCheck size={11} /> Committed
        </div>
        <span className="text-[9px] uppercase px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300">
          public source
        </span>
      </div>
      {mitigations.length === 0 ? (
        <div className="text-xs text-zinc-400 leading-relaxed">
          No public operator commitments documented yet. Real proffer text, CUP conditions, and BOS
          hearing transcripts surface here once cataloged.
        </div>
      ) : (
        <ul className="space-y-2">
          {mitigations.map((m) => (
            <li key={m.id} className="border-l-2 border-emerald-500/40 pl-2 text-xs">
              <div className="text-zinc-100">{m.text}</div>
              <div className="text-[10px] text-zinc-500 mt-0.5 inline-flex items-center gap-1 flex-wrap">
                <span>{m.committer}</span>
                <span>·</span>
                <span>{m.source_type}</span>
                <ProvenanceBadge
                  kind={m.source_url ? "primary" : "ai"}
                  label={m.source_url ? `verified ${m.verifiability}` : "ai synth"}
                />
                {m.source_url && (
                  <a href={m.source_url} target="_blank" rel="noreferrer"
                     className="text-emerald-400 hover:underline inline-flex items-center gap-0.5 ml-1">
                    source <ExternalLink size={9} />
                  </a>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Row({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <li className="flex items-baseline justify-between gap-2 border-b border-zinc-800/60 pb-1.5 last:border-0 last:pb-0">
      <div>
        <div className="text-zinc-200">{label}</div>
        {sub && <div className="text-[10px] text-zinc-500">{sub}</div>}
      </div>
      <div className="text-white font-mono tabular-nums">{value}</div>
    </li>
  );
}
