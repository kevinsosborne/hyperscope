"use client";
import { useEffect, useRef } from "react";
import { Play, Pause } from "lucide-react";
import * as Slider from "@radix-ui/react-slider";
import { useHyperscope } from "@/lib/store";
import { formatMW } from "@/lib/utils";

const START_YEAR = 2000;
const END_YEAR = 2026;
const STEP_MS = 380; // 10s total to traverse 26 years

export default function TimeSlider() {
  const { year, setYear, playing, setPlaying, facilities } = useHyperscope();
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Play loop
  useEffect(() => {
    if (!playing) {
      if (intervalRef.current) clearInterval(intervalRef.current);
      return;
    }
    intervalRef.current = setInterval(() => {
      const next = year + 1;
      if (next > END_YEAR) {
        setPlaying(false);
        return;
      }
      setYear(next);
    }, STEP_MS);
    return () => {
      if (intervalRef.current) clearInterval(intervalRef.current);
    };
  }, [playing, year, setYear, setPlaying]);

  // Counters for the visible year
  const visible = facilities.filter((f) => !f.year_online || f.year_online <= year);
  const totalMW = visible.reduce((sum, f) => sum + (f.mw_est || 0), 0);
  const opCounts = new Map<string, number>();
  visible.forEach((f) => opCounts.set(f.operator_name, (opCounts.get(f.operator_name) || 0) + 1));
  const topOp = Array.from(opCounts.entries()).sort((a, b) => b[1] - a[1])[0]?.[0] || "—";
  const countyCounts = new Map<string, number>();
  visible.forEach((f) => countyCounts.set(f.county, (countyCounts.get(f.county) || 0) + 1));
  const topCounty = Array.from(countyCounts.entries()).sort((a, b) => b[1] - a[1])[0]?.[0] || "—";

  return (
    <div className="absolute bottom-4 left-1/2 -translate-x-1/2 z-10 bg-zinc-900/95 backdrop-blur-md border border-zinc-700 rounded-xl px-6 py-4 shadow-2xl w-[720px]">
      <div className="flex items-center gap-4">
        <button
          onClick={() => {
            if (year >= END_YEAR && !playing) setYear(START_YEAR);
            setPlaying(!playing);
          }}
          className="bg-orange-500 hover:bg-orange-400 transition-colors text-white rounded-full w-10 h-10 grid place-items-center flex-shrink-0"
          aria-label={playing ? "Pause" : "Play"}
        >
          {playing ? <Pause size={18} /> : <Play size={18} fill="white" />}
        </button>
        <div className="flex-1">
          <Slider.Root
            className="relative flex items-center select-none touch-none w-full h-6"
            value={[year]}
            min={START_YEAR}
            max={END_YEAR}
            step={1}
            onValueChange={(v) => {
              if (playing) setPlaying(false);
              setYear(v[0]);
            }}
          >
            <Slider.Track className="bg-zinc-700 relative grow rounded-full h-1.5">
              <Slider.Range className="absolute bg-orange-500 rounded-full h-full" />
            </Slider.Track>
            <Slider.Thumb className="block w-5 h-5 bg-white rounded-full shadow-lg focus:outline-none hover:scale-110 transition-transform" />
          </Slider.Root>
        </div>
        <div className="text-3xl font-mono font-bold text-white tabular-nums w-20 text-center">{year}</div>
      </div>
      <div className="flex justify-between mt-3 text-xs text-zinc-400 font-mono">
        <div><span className="text-zinc-500">Facilities:</span> <span className="text-white font-semibold">{visible.length}</span></div>
        <div><span className="text-zinc-500">Total Load:</span> <span className="text-white font-semibold">{formatMW(totalMW)}</span></div>
        <div><span className="text-zinc-500">Top Operator:</span> <span className="text-white font-semibold">{topOp}</span></div>
        <div><span className="text-zinc-500">Top County:</span> <span className="text-white font-semibold">{topCounty}</span></div>
      </div>
    </div>
  );
}
