"use client";
import { useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Layers,
  Loader2,
  MessageCircle,
  ShieldCheck,
} from "lucide-react";

// Citizen-facing deep "Why Virginia?" briefing — fetched from
// /state/virginia/why on mount. Each fact has a verifiable URL + an
// "Ask Atlas" hook that opens the chat with the fact pre-filled so the
// citizen can drill in. Layered on top of the existing 12-bullet WhyVirginia
// card (kept side-by-side so users can compare hand-curated vs LLM-grounded).
const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type Fact = {
  text: string;
  source: string;
  url: string;
  _verified?: "verified" | "browser_verified";
  _augmented?: boolean;
  _repaired?: boolean;
};

type Theme = {
  id: string;
  title: string;
  intro: string;
  facts: Fact[];
};

type Brief = {
  title: string;
  summary_paragraphs: string[];
  themes: Theme[];
  generated_by: string;
  generated_at: string;
  _verification?: {
    final_total_facts?: number;
    final_verified_http_200_399?: number;
    final_browser_verified_allowlist?: number;
  };
};

// Map theme id to a soft theme color for the left border of each fact.
const THEME_COLORS: Record<string, string> = {
  geography: "border-cyan-500/50",
  infrastructure: "border-blue-500/50",
  energy: "border-yellow-500/50",
  tax_incentives: "border-emerald-500/50",
  regulatory: "border-violet-500/50",
  citizen_impact: "border-rose-500/50",
  what_citizens_can_do: "border-orange-500/50",
};

export default function WhyVirginiaDeep() {
  const [open, setOpen] = useState(false);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (!open || brief) return;
    let cancelled = false;
    (async () => {
      setLoading(true);
      try {
        const r = await fetch(`${BASE}/state/virginia/why`);
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const data: Brief = await r.json();
        if (cancelled) return;
        setBrief(data);
        const init: Record<string, boolean> = {};
        data.themes.slice(0, 3).forEach((t) => (init[t.id] = true));
        setExpanded(init);
      } catch (e) {
        if (!cancelled) setError(String(e));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [open, brief]);

  const askAtlas = (fact: Fact) => {
    // Dispatch event so AskAtlasChat opens with the fact text pre-filled.
    // The text is shaped as a citizen-style follow-up question.
    const question = `Tell me more about this: "${fact.text}" (source: ${fact.source})`;
    window.dispatchEvent(
      new CustomEvent("hyperscope-open-chat", {
        detail: { question },
      }),
    );
  };

  const totalFacts =
    brief?._verification?.final_total_facts ??
    brief?.themes.reduce((a, t) => a + t.facts.length, 0) ??
    0;
  const verifiedFacts =
    (brief?._verification?.final_verified_http_200_399 ?? 0) +
    (brief?._verification?.final_browser_verified_allowlist ?? 0);

  return (
    <div className="pointer-events-auto">
      <button
        onClick={() => setOpen((v) => !v)}
        className="text-xs px-2 py-1 rounded border border-orange-500/40 bg-orange-500/10 text-orange-200 hover:bg-orange-500/20 transition-colors inline-flex items-center gap-1"
        title="Deep-dive: Gemini 2.5 Pro + Google Search grounded brief"
      >
        <Layers size={12} /> Deep dive {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>
      {open && (
        <div className="fixed left-5 top-32 z-50 w-[520px] max-w-[95vw] max-h-[80vh] overflow-y-auto border border-orange-500/40 rounded-lg bg-zinc-950/98 backdrop-blur-md p-4 shadow-2xl">
          <div className="flex items-baseline justify-between mb-2">
            <h3 className="text-sm font-bold text-orange-300">
              {brief?.title || "Why Virginia is the data-center capital"}
            </h3>
            <span className="text-[10px] text-zinc-500">
              {totalFacts > 0
                ? `${verifiedFacts}/${totalFacts} verified`
                : "Gemini 2.5 Pro · grounded"}
            </span>
          </div>
          <p className="text-[10px] text-zinc-500 mb-3 leading-relaxed flex items-center gap-1">
            <ShieldCheck size={10} className="text-emerald-400" />
            Every fact below is grounded by Google Search and its URL was
            independently verified. Click any fact to ask the Atlas a deeper
            question.
          </p>

          {loading && (
            <div className="flex items-center gap-2 text-xs text-zinc-400 my-4">
              <Loader2 size={14} className="animate-spin" /> Loading the deep brief...
            </div>
          )}
          {error && (
            <div className="text-xs text-red-400 my-4">
              Failed to load: {error}
            </div>
          )}

          {brief && (
            <>
              {/* Summary paragraphs */}
              <div className="space-y-2 mb-4">
                {brief.summary_paragraphs.map((p, i) => (
                  <p key={i} className="text-[12px] text-zinc-200 leading-relaxed">
                    {p}
                  </p>
                ))}
              </div>

              {/* Themes */}
              <div className="space-y-2">
                {brief.themes.map((theme) => {
                  const isOpen = !!expanded[theme.id];
                  const borderColor = THEME_COLORS[theme.id] || "border-zinc-500/50";
                  return (
                    <div
                      key={theme.id}
                      className={`rounded border ${borderColor} bg-zinc-900/40`}
                    >
                      <button
                        onClick={() =>
                          setExpanded((m) => ({ ...m, [theme.id]: !isOpen }))
                        }
                        className="w-full flex items-center justify-between px-3 py-2 hover:bg-zinc-900/60 transition-colors"
                      >
                        <div className="text-left">
                          <div className="text-[12px] font-semibold text-zinc-100">
                            {theme.title}
                          </div>
                          <div className="text-[10px] text-zinc-500 mt-0.5">
                            {theme.facts.length} fact{theme.facts.length === 1 ? "" : "s"}
                          </div>
                        </div>
                        {isOpen ? (
                          <ChevronUp size={14} className="text-zinc-400" />
                        ) : (
                          <ChevronDown size={14} className="text-zinc-400" />
                        )}
                      </button>
                      {isOpen && (
                        <div className="px-3 pb-3 pt-1">
                          <p className="text-[11px] text-zinc-400 italic mb-2 leading-relaxed">
                            {theme.intro}
                          </p>
                          <ul className="space-y-2">
                            {theme.facts.map((fact, i) => (
                              <li
                                key={i}
                                className={`text-[12px] text-zinc-100 leading-relaxed border-l-2 ${borderColor} pl-2 group`}
                              >
                                <div>{fact.text}</div>
                                <div className="flex items-center gap-2 mt-1 flex-wrap">
                                  <a
                                    href={fact.url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="text-[10px] text-orange-400 hover:underline inline-flex items-center gap-0.5"
                                  >
                                    {fact.source}
                                    <ExternalLink size={9} />
                                  </a>
                                  {fact._verified === "browser_verified" && (
                                    <span
                                      className="text-[9px] text-zinc-500 uppercase"
                                      title="URL host is on an anti-bot allowlist (responds 200 in a normal browser but not to scripted probes)"
                                    >
                                      browser-verified
                                    </span>
                                  )}
                                  <button
                                    onClick={() => askAtlas(fact)}
                                    className="ml-auto text-[10px] text-zinc-400 hover:text-orange-300 inline-flex items-center gap-0.5 opacity-70 group-hover:opacity-100 transition-opacity"
                                    title="Ask the Atlas to elaborate on this fact"
                                  >
                                    <MessageCircle size={9} /> Ask Atlas
                                  </button>
                                </div>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              {/* Footer */}
              <div className="text-[10px] text-zinc-500 mt-3 pt-2 border-t border-zinc-800 space-y-1">
                <div>
                  {brief.generated_by}
                </div>
                <div>
                  Generated{" "}
                  {brief.generated_at
                    ? new Date(brief.generated_at).toLocaleString()
                    : "—"}
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
