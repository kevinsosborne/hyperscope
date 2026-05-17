"use client";
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Loader2, XCircle, Circle, Zap, FileCode, ExternalLink, Play, RefreshCw } from "lucide-react";
import { subscribePipeline, triggerPipeline, type PipelineEvent } from "@/lib/api";
import { cn } from "@/lib/utils";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

// Nodes shown in graph + a one-liner of what they actually UPDATE for the
// citizen. Pipeline only runs when the user explicitly hits a button —
// auto-fire on tab open is gone, because for cached facilities nothing
// changes and the animation was theater.
const NODES = [
  { id: "N2_meeting_hunter",         label: "Meeting Hunter",         model: "Gemini Flash",        updates: "Surface new BOS / Planning meetings for this facility" },
  { id: "N3_transcripts_fetch",      label: "Transcripts Fetch",      model: "youtube-transcript",  updates: "Pull fresh transcripts for any new meetings" },
  { id: "N4_news_fetch",             label: "News Fetch",             model: "Google News RSS",     updates: "Refresh the News tab with new articles" },
  { id: "N5_concern_extractor",      label: "Concern Extractor",      model: "Gemini Flash (1M)",   updates: "Extract verbatim citizen quotes from transcripts" },
  { id: "N6_concern_classifier",     label: "Concern Classifier",     model: "Gemini Flash-Lite",   updates: "Tag each quote with category + sentiment" },
  { id: "N8_best_practices_auditor", label: "Best-Practices Auditor", model: "Gemini Pro + RAG",    updates: "Re-score facility vs JLARC + Loudoun overlay + PWC DCOZO" },
  { id: "N9_facility_synthesizer",   label: "Facility Synthesizer",   model: "Gemini Pro",          updates: "Rewrite the 3-paragraph executive brief on Overview tab" },
];

type NodeState = {
  status: "idle" | "started" | "complete" | "failed";
  message?: string;
};

export default function PipelineGraph({ facilityId, onComplete }: {
  facilityId: number;
  onComplete?: (events: PipelineEvent[]) => void;
}) {
  const [states, setStates] = useState<Record<string, NodeState>>({});
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [running, setRunning] = useState(false);
  const [runMode, setRunMode] = useState<"cached" | "live">("cached");
  const [runEpoch, setRunEpoch] = useState(0);
  const hasRun = runEpoch > 0;

  const runPipeline = useCallback((live: boolean) => {
    setRunMode(live ? "live" : "cached");
    setRunEpoch((n) => n + 1);
  }, []);

  // Reset state when facility changes
  useEffect(() => {
    setStates({});
    setEvents([]);
    setRunning(false);
    setRunEpoch(0);
  }, [facilityId]);

  // Only fire when user explicitly clicks a button (runEpoch > 0)
  useEffect(() => {
    if (runEpoch === 0) return;
    let mounted = true;
    let src: EventSource | null = null;
    (async () => {
      setRunning(true);
      setStates({});
      setEvents([]);
      const { job_id } = await triggerPipeline(
        "facility",
        { facility_id: facilityId },
        { live: runMode === "live" },
      );
      if (!mounted) return;
      src = subscribePipeline(
        job_id,
        (ev) => {
          setEvents((prev) => [...prev, ev]);
          setStates((prev) => ({
            ...prev,
            [ev.node]: { status: ev.status as NodeState["status"], message: ev.message },
          }));
        },
        () => {
          setRunning(false);
          setEvents((curr) => {
            onComplete?.(curr);
            return curr;
          });
        },
      );
    })();
    return () => {
      mounted = false;
      src?.close();
    };
  }, [facilityId, runEpoch, runMode, onComplete]);

  return (
    <div className="space-y-2">
      <div className="text-xs text-zinc-400 leading-relaxed border-l-2 border-orange-500/60 pl-3 py-1.5 space-y-1">
        <div>
          Hyperscope&apos;s data for this facility is already loaded. Click <span className="text-orange-300 font-semibold">Refresh analysis</span> below to re-run the RocketRide agents and pull <span className="text-zinc-200">new news, fresh quotes, updated best-practices scores, and a rewritten executive brief</span>.
        </div>
        <div className="text-zinc-500">
          Cached replay = pre-recorded SSE tape (~10 sec, free). Live mode = real Gemini calls (~30 sec, ~$0.10).
        </div>
      </div>
      <div className="border border-zinc-700 rounded-lg bg-zinc-900/80 p-3">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <div className="text-xs uppercase tracking-wider text-orange-300 font-semibold">RocketRide Pipeline</div>
            <a
              href={`${BASE}/pipeline/source/facility`}
              target="_blank"
              rel="noreferrer"
              className="text-[10px] text-zinc-400 hover:text-orange-300 inline-flex items-center gap-0.5 border border-zinc-700 hover:border-orange-500/50 rounded px-1.5 py-0.5"
              title="hyperscope-facility.pipe (authored in Google Antigravity IDE)"
            >
              <FileCode size={10} /> .pipe source <ExternalLink size={9} />
            </a>
          </div>
          {hasRun && (
            <div className="flex items-center gap-2">
              <span className={cn(
                "text-[10px] px-1.5 py-0.5 rounded font-mono uppercase",
                runMode === "live" ? "bg-orange-500/20 text-orange-300" : "bg-zinc-800 text-zinc-400",
              )}>
                {runMode === "live" ? "live LLMs" : "cached replay"}
              </span>
              <div className="text-xs text-zinc-500">{running ? "running…" : "complete"}</div>
            </div>
          )}
        </div>

        {!hasRun ? (
          <div className="text-center py-3">
            <div className="text-xs text-zinc-400 mb-3">
              Pipeline is idle. Nothing will change unless you trigger a refresh.
            </div>
            <div className="flex items-center justify-center gap-2">
              <button
                onClick={() => runPipeline(false)}
                className="text-sm px-3 py-1.5 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-100 inline-flex items-center gap-1.5"
                title="Replay cached event tape (~10 sec, free)"
              >
                <Play size={13} /> Cached replay
              </button>
              <button
                onClick={() => runPipeline(true)}
                className="text-sm px-3 py-1.5 rounded bg-orange-500 hover:bg-orange-400 text-white inline-flex items-center gap-1.5 font-medium"
                title="Bypass cache + hit live Gemini APIs (~30 sec, ~$0.10)"
              >
                <Zap size={13} /> Refresh analysis (live)
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className="space-y-1.5">
              {NODES.map((n) => {
                const st = states[n.id]?.status || "idle";
                const Icon =
                  st === "complete" ? CheckCircle2 :
                  st === "failed" ? XCircle :
                  st === "started" ? Loader2 : Circle;
                const color =
                  st === "complete" ? "text-emerald-400" :
                  st === "failed" ? "text-red-400" :
                  st === "started" ? "text-orange-400 animate-spin" :
                  "text-zinc-600";
                return (
                  <div key={n.id} className="border-l-2 border-zinc-800 pl-3 py-1 hover:border-orange-500/40 transition-colors">
                    <div className="flex items-center gap-2 text-sm">
                      <Icon size={14} className={cn("flex-shrink-0", color)} />
                      <span className={cn("font-medium", st === "idle" ? "text-zinc-500" : "text-zinc-100")}>
                        {n.label}
                      </span>
                      <span className="text-[10px] text-zinc-500 font-mono ml-1">{n.model}</span>
                    </div>
                    <div className="text-[11px] text-zinc-500 ml-6 leading-snug">
                      Updates: {n.updates}
                    </div>
                    {states[n.id]?.message && st !== "idle" && (
                      <div className="text-[11px] text-zinc-400 ml-6 leading-snug italic">
                        {states[n.id]!.message}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
            <div className="flex items-center gap-2 mt-3 pt-3 border-t border-zinc-800">
              <button
                onClick={() => runPipeline(false)}
                disabled={running}
                className="text-xs px-2 py-1 rounded bg-zinc-800 hover:bg-zinc-700 disabled:opacity-40 text-zinc-200 inline-flex items-center gap-1"
              >
                <RefreshCw size={11} /> Replay cached
              </button>
              <button
                onClick={() => runPipeline(true)}
                disabled={running}
                className="text-xs px-2 py-1 rounded bg-orange-500/80 hover:bg-orange-500 disabled:opacity-40 text-white inline-flex items-center gap-1"
                title="Bypass cache + hit live Gemini APIs"
              >
                <Zap size={11} /> Refresh live
              </button>
              <span className="text-[10px] text-zinc-500 ml-auto">{events.length} events</span>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
