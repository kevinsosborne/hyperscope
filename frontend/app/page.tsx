"use client";
import { useEffect } from "react";
import Link from "next/link";
import { fetchAtlas } from "@/lib/api";
import { useHyperscope } from "@/lib/store";
import Map from "@/components/Map";
import TimeSlider from "@/components/TimeSlider";
import FacilityPanel from "@/components/FacilityPanel";
import AskAtlasChat from "@/components/AskAtlasChat";
import ConcernCloud from "@/components/ConcernCloud";

export default function Home() {
  const facilities = useHyperscope((s) => s.facilities);
  const setFacilities = useHyperscope((s) => s.setFacilities);

  useEffect(() => {
    fetchAtlas()
      .then(setFacilities)
      .catch((e) => console.error("Atlas fetch failed:", e));
  }, [setFacilities]);

  return (
    <main className="relative h-screen w-screen overflow-hidden bg-zinc-950 text-white">
      <header className="absolute top-0 left-0 right-0 z-10 px-5 py-3 bg-gradient-to-b from-zinc-950/95 to-transparent flex items-start justify-between">
        <div className="pointer-events-none">
          <div className="flex items-baseline gap-3">
            <h1 className="text-2xl font-black text-white tracking-tight">Hyperscope</h1>
            <span className="text-xs text-zinc-400 uppercase tracking-wider">Virginia Data Center Atlas</span>
          </div>
          <p className="text-xs text-zinc-500 mt-0.5">Citizen empowerment for the AI build-out — see the facts, weigh the trade-offs, verify the ordinances.</p>
        </div>
        <nav className="flex items-center gap-4 text-sm font-medium pointer-events-auto">
          <Link href="/why-virginia" className="text-orange-300 hover:text-orange-400 transition-colors">Why Virginia?</Link>
          <Link href="/citizen-toolkit" className="text-emerald-300 hover:text-emerald-400 transition-colors">Citizen toolkit</Link>
          <Link href="/counties" className="text-zinc-300 hover:text-orange-400 transition-colors">Counties</Link>
          <Link href="/operators" className="text-zinc-300 hover:text-orange-400 transition-colors">Operators</Link>
          <Link href="/growth" className="text-zinc-300 hover:text-orange-400 transition-colors">Growth</Link>
          <Link href="/methodology" className="text-zinc-300 hover:text-orange-400 transition-colors">Methodology</Link>
          <div className="flex items-center gap-1.5 text-[10px]">
            <a
              href="https://github.com/rocketride-org/rocketride-server"
              target="_blank"
              rel="noreferrer"
              className="px-1.5 py-0.5 rounded border border-orange-500/40 bg-orange-500/10 text-orange-300 hover:bg-orange-500/20 transition-colors uppercase font-semibold tracking-wide"
              title="Built on the RocketRide pipeline framework"
            >
              RocketRide
            </a>
            <span className="text-zinc-600">×</span>
            <span
              className="px-1.5 py-0.5 rounded border border-blue-500/40 bg-blue-500/10 text-blue-300 uppercase font-semibold tracking-wide"
              title="Authored in Google Antigravity IDE"
            >
              Antigravity
            </span>
          </div>
        </nav>
      </header>

      <Map facilities={facilities} />
      <ConcernCloud />
      <TimeSlider />
      <FacilityPanel />
      <AskAtlasChat />
    </main>
  );
}
