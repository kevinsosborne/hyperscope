"use client";
import { useEffect, useState } from "react";
import { X, MapPin, Loader2, CheckCircle2 } from "lucide-react";
import { useHyperscope } from "@/lib/store";
import { triggerPipeline, subscribePipeline, type PipelineEvent } from "@/lib/api";
import { cn } from "@/lib/utils";

const NODES = [
  { id: "S1_reverse_geocode", label: "Reverse Geocode" },
  { id: "S2_infra_lookup", label: "Infrastructure" },
  { id: "S3_zoning_lookup", label: "Zoning" },
  { id: "S4_concern_profile", label: "County Concerns" },
  { id: "S5_narrative", label: "Synthesizing" },
];

export default function SuitabilityPopover() {
  const click = useHyperscope((s) => s.suitabilityClick);
  const setClick = useHyperscope((s) => s.setSuitabilityClick);
  const [events, setEvents] = useState<Record<string, PipelineEvent>>({});
  const [hospitality, setHospitality] = useState<"green" | "yellow" | "red" | null>(null);
  const [narrative, setNarrative] = useState<string>("");
  const [running, setRunning] = useState(false);

  useEffect(() => {
    if (!click) {
      setEvents({});
      setHospitality(null);
      setNarrative("");
      return;
    }
    setRunning(true);
    setEvents({});
    let src: EventSource | null = null;
    (async () => {
      const { job_id } = await triggerPipeline("suitability", { lat: click.lat, lng: click.lng });
      src = subscribePipeline(
        job_id,
        (ev) => {
          setEvents((prev) => ({ ...prev, [ev.node]: ev }));
          if (ev.node === "S5_narrative" && ev.payload) {
            const p = ev.payload as { narrative?: string; hospitality?: "green" | "yellow" | "red" };
            if (p.narrative) setNarrative(p.narrative);
            if (p.hospitality) setHospitality(p.hospitality);
          }
        },
        () => setRunning(false),
      );
    })();
    return () => { src?.close(); };
  }, [click]);

  if (!click) return null;

  const color = hospitality === "green" ? "bg-emerald-500" :
                hospitality === "yellow" ? "bg-amber-500" :
                hospitality === "red" ? "bg-red-500" : "bg-zinc-700";

  return (
    <div className="absolute top-20 left-5 z-30 w-[420px] bg-zinc-950 border border-zinc-700 rounded-xl shadow-2xl">
      <div className="flex items-center justify-between px-4 py-3 border-b border-zinc-800">
        <div className="flex items-center gap-2">
          <MapPin size={16} className="text-orange-400" />
          <div>
            <div className="text-sm font-bold">Could a 100 MW DC go here?</div>
            <div className="text-[10px] text-zinc-500 font-mono">
              {click.lat.toFixed(4)}°N, {click.lng.toFixed(4)}°W · Suitability pipeline
            </div>
          </div>
        </div>
        <button onClick={() => setClick(null)} className="text-zinc-400 hover:text-white">
          <X size={18} />
        </button>
      </div>

      <div className="p-4 space-y-2">
        <div className="text-xs uppercase tracking-wider text-zinc-500 mb-1">Pipeline</div>
        {NODES.map((n) => {
          const st = events[n.id]?.status;
          const Icon = st === "complete" ? CheckCircle2 : Loader2;
          return (
            <div key={n.id} className="flex items-center gap-2 text-sm">
              <Icon
                size={13}
                className={cn(
                  st === "complete" ? "text-emerald-400" : "text-zinc-600",
                  st !== "complete" && running ? "animate-spin" : "",
                )}
              />
              <span className={cn(st === "complete" ? "text-zinc-200" : "text-zinc-500")}>
                {n.label}
              </span>
              {events[n.id]?.message && (
                <span className="text-[10px] text-zinc-500 ml-auto truncate max-w-[200px]">
                  {events[n.id]!.message}
                </span>
              )}
            </div>
          );
        })}

        {(hospitality || !running) && (
          <div className="mt-4 pt-3 border-t border-zinc-800">
            <div className="flex items-center gap-2 mb-2">
              <span className={cn("w-3 h-3 rounded-full", color)} />
              <span className="text-xs uppercase tracking-wider text-zinc-400 font-bold">
                Hospitality: {hospitality || "computing..."}
              </span>
            </div>
            <p className="text-sm text-zinc-300 leading-relaxed">{narrative || (running ? "..." : "(no narrative)")}</p>
          </div>
        )}
      </div>
    </div>
  );
}
