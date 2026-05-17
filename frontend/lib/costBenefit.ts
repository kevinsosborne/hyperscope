// Industry-comp estimates for per-facility benefit projections.
// Every consumer must visibly label these as estimates, never as fact.
//
// Sources:
//   - Capex $10M/MW: data center industry blue-book median (JLL, Uptime Institute)
//   - Jobs construction 1.5/MW: VEDP + AVA-region construction reports
//   - Jobs ops 0.05/MW: JLARC 2024 Table 3-2
//   - Water 3.5M gal/yr/MW: Uptime Global Data Center Survey 2023 industry avg

export function estimateTaxShare(
  facilityMw: number | null | undefined,
  countyMw: number | null | undefined,
  countyTaxUsd: number | null | undefined,
): number {
  if (!facilityMw || !countyMw || !countyTaxUsd || countyMw <= 0) return 0;
  return Math.round((facilityMw / countyMw) * countyTaxUsd);
}

export function estimateTaxSharePct(
  facilityMw: number | null | undefined,
  countyMw: number | null | undefined,
): number {
  if (!facilityMw || !countyMw || countyMw <= 0) return 0;
  return (facilityMw / countyMw) * 100;
}

export function estimateCapex(mw: number | null | undefined): number {
  if (!mw) return 0;
  return Math.round(mw * 10_000_000);
}

export function estimateConstructionJobs(mw: number | null | undefined): number {
  if (!mw) return 0;
  return Math.round(mw * 1.5);
}

export function estimateOpsJobs(mw: number | null | undefined): number {
  if (!mw) return 0;
  return Math.round(mw * 0.05 * 100) / 100;
}

export function estimateAnnualWaterGal(mw: number | null | undefined): number {
  if (!mw) return 0;
  return Math.round(mw * 3_500_000);
}

export function fmtUSDCompact(n: number): string {
  if (n >= 1e9) return `$${(n / 1e9).toFixed(1)}B`;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(0)}M`;
  if (n >= 1e3) return `$${(n / 1e3).toFixed(0)}K`;
  return n > 0 ? `$${n.toLocaleString()}` : "—";
}

export function fmtGalCompact(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)}B gal/yr`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M gal/yr`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(0)}K gal/yr`;
  return n > 0 ? `${n.toLocaleString()} gal/yr` : "—";
}
