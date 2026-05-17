"use client";
import { useEffect, useState } from "react";
import { Droplet, Volume2, Truck, Zap, DollarSign, Eye, Map, EyeOff, Heart, CircleHelp } from "lucide-react";
import { useHyperscope } from "@/lib/store";
import { cn, categoryColor } from "@/lib/utils";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type CategoryCount = { category: string; n: number };

const ICONS: Record<string, React.ComponentType<{ size?: number }>> = {
  water: Droplet,
  noise: Volume2,
  traffic: Truck,
  power: Zap,
  tax: DollarSign,
  viewshed: Eye,
  "land-use": Map,
  transparency: EyeOff,
  health: Heart,
  other: CircleHelp,
};

export default function ConcernCloud() {
  const [counts, setCounts] = useState<CategoryCount[]>([]);
  const [activeCategory, setActiveCategoryLocal] = useState<string | null>(null);
  const setOperatorFilter = useHyperscope((s) => s.setOperatorFilter);

  useEffect(() => {
    fetch(`${BASE}/atlas/query`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tool: "sql_query",
        args: { query: "SELECT category, COUNT(*) AS n FROM concerns GROUP BY category ORDER BY n DESC" },
      }),
    })
      .then((r) => r.json())
      .then((d) => setCounts(d.result || []))
      .catch(console.error);
  }, []);

  if (counts.length === 0) return null;

  const total = counts.reduce((s, c) => s + c.n, 0);
  const maxN = Math.max(...counts.map((c) => c.n));

  const handleClick = (cat: string) => {
    if (activeCategory === cat) {
      setActiveCategoryLocal(null);
      setOperatorFilter(null);
    } else {
      setActiveCategoryLocal(cat);
    }
    // Custom event for map to listen
    window.dispatchEvent(new CustomEvent("hyperscope-category-filter", {
      detail: { category: activeCategory === cat ? null : cat },
    }));
  };

  return (
    <div className="absolute top-24 left-5 z-10 bg-zinc-900/90 backdrop-blur-md border border-zinc-700 rounded-xl px-3 py-2 shadow-xl max-w-[300px]">
      <div className="text-[10px] uppercase tracking-wider text-zinc-500 font-bold mb-1.5">
        Concerns ({total} quotes)
      </div>
      <div className="flex flex-wrap gap-1.5 max-w-[280px]">
        {counts.map((c) => {
          const Icon = ICONS[c.category] || CircleHelp;
          const size = 11 + Math.round((c.n / maxN) * 6); // 11-17px text
          const active = activeCategory === c.category;
          return (
            <button
              key={c.category}
              onClick={() => handleClick(c.category)}
              className={cn(
                "inline-flex items-center gap-1 px-2 py-1 rounded-full transition-all border",
                active
                  ? "bg-orange-500 border-orange-400 text-white"
                  : "bg-zinc-800 border-zinc-700 hover:border-zinc-500 text-zinc-300"
              )}
              style={{ fontSize: `${size}px` }}
              title={`${c.category}: ${c.n} concerns`}
            >
              <Icon size={12} />
              <span className="font-semibold">{c.category}</span>
              <span className="text-[9px] font-mono opacity-70">{c.n}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
