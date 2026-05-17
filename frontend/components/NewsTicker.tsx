"use client";
import { useEffect, useState } from "react";
import { Newspaper, ExternalLink } from "lucide-react";
import { useHyperscope } from "@/lib/store";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type Item = {
  meeting_id: number;
  facility_id: number;
  facility_name: string;
  operator_name: string;
  county: string;
  title: string;
  meeting_date: string;
  youtube_url: string | null;
  n_concerns: number;
};

export default function NewsTicker() {
  const [items, setItems] = useState<Item[]>([]);
  const setSelected = useHyperscope((s) => s.setSelectedFacilityId);
  const playing = useHyperscope((s) => s.playing);

  useEffect(() => {
    fetch(`${BASE}/atlas/query`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tool: "sql_query",
        args: {
          query: `
            SELECT m.id AS meeting_id, m.facility_id, m.title, m.meeting_date, m.youtube_url,
                   f.name AS facility_name, f.county, o.name AS operator_name,
                   (SELECT COUNT(*) FROM concerns WHERE meeting_id = m.id) AS n_concerns
            FROM meetings m
            JOIN facilities f ON f.id = m.facility_id
            JOIN operators o ON o.id = f.operator_id
            WHERE m.transcript_available = 1
            ORDER BY m.meeting_date DESC LIMIT 20
          `,
        },
      }),
    })
      .then((r) => r.json())
      .then((d) => setItems(d.result || []))
      .catch(console.error);
  }, []);

  if (items.length === 0 || playing) return null;

  return (
    <div className="absolute bottom-0 left-0 right-0 z-[5] bg-zinc-950/95 backdrop-blur-md border-t border-zinc-800 overflow-hidden h-9 pointer-events-none">
      <div className="flex items-center h-full pointer-events-auto">
        <div className="flex-shrink-0 px-3 h-full grid place-items-center bg-orange-500/20 border-r border-orange-500/30">
          <Newspaper size={14} className="text-orange-400" />
        </div>
        <div className="ticker-track flex items-center gap-8 whitespace-nowrap text-xs animate-ticker">
          {[...items, ...items].map((m, i) => (
            <button
              key={`${m.meeting_id}-${i}`}
              onClick={() => setSelected(m.facility_id)}
              className="inline-flex items-center gap-2 hover:text-orange-400 text-zinc-300 font-mono"
            >
              <span className="text-zinc-500">{m.meeting_date}</span>
              <span className="text-orange-400 font-bold">{m.county}</span>
              <span className="text-zinc-200">{m.title.length > 70 ? m.title.slice(0, 70) + "…" : m.title}</span>
              <span className="text-zinc-500">— {m.operator_name}</span>
              {m.n_concerns > 0 && (
                <span className="text-orange-300 font-semibold">{m.n_concerns} concerns</span>
              )}
              <ExternalLink size={10} className="text-zinc-500" />
            </button>
          ))}
        </div>
      </div>

      <style jsx>{`
        @keyframes ticker {
          0% { transform: translateX(0); }
          100% { transform: translateX(-50%); }
        }
        .animate-ticker {
          animation: ticker 90s linear infinite;
        }
        .animate-ticker:hover {
          animation-play-state: paused;
        }
      `}</style>
    </div>
  );
}
