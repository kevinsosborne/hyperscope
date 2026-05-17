"use client";
import { useState, useRef, useEffect } from "react";
import { X, Send, Loader2, Sparkles, FileText, ExternalLink } from "lucide-react";
import ProvenanceBadge, { ProvenanceKind } from "./ProvenanceBadge";

const BASE = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

type Citation = {
  document: string;
  chunk_preview?: string;
  page_number?: number;
  uri?: string | null;
  kind?: ProvenanceKind;
  score?: number;
  county_tag?: string;
  doc_tag?: string;
  speaker?: string;
  category?: string;
};

type Msg = {
  role: "user" | "agent";
  text: string;
  tool_plan?: string[];
  citations?: Citation[];
  kind?: string;
};

// Citizen-voice question set — hits each of the new RAG-grounded dispatch
// kinds (concerns, commitments, ordinance, state policy) at least once.
const SUGGESTED = [
  "What are the main concerns about data centers in Prince William County?",
  "What did AWS commit to for the PW Digital Gateway site?",
  "What does the Loudoun zoning ordinance say about noise?",
  "What does JLARC 2024 say about data center water use?",
  "What's Virginia's policy on residential rate protection?",
  "Has anyone challenged a data center on environmental grounds?",
];

function prettyDocName(raw: string): string {
  if (!raw) return "Source";
  // Strip known prefixes
  let s = raw.replace(/^(LOUDOUN_|PWC_|VA_POLICY_|NEWS_)/, "");
  // Strip facility-id or county prefix immediately after NEWS_/LOUDOUN_
  s = s.replace(/^\d+_/, "").replace(/^[a-z-]+_/, "");
  // Replace separators
  s = s.replace(/[_-]+/g, " ");
  // Cap length
  if (s.length > 80) s = s.slice(0, 78) + "…";
  // Title-case (lite)
  return s.replace(/\b([a-z])/g, (m) => m.toUpperCase());
}

function CitationCard({ c, idx }: { c: Citation; idx: number }) {
  const kind: ProvenanceKind = c.kind || "rag";
  const tag = c.county_tag || c.doc_tag || c.category;
  const preview = (c.chunk_preview || "").slice(0, 260);
  const display = prettyDocName(c.document);
  const host = c.uri ? (() => { try { return new URL(c.uri).host.replace(/^www\./, ""); } catch { return ""; } })() : "";

  return (
    <div className="border border-zinc-800 bg-zinc-900/70 rounded-md p-2.5 hover:border-orange-500/50 transition-colors">
      <div className="flex items-start gap-2 mb-1.5">
        <div className="flex-shrink-0 w-5 h-5 rounded-full bg-orange-500/15 border border-orange-500/40 flex items-center justify-center text-[10px] font-mono text-orange-300 mt-0.5">
          {idx + 1}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-baseline justify-between gap-2 mb-0.5">
            <div className="text-[11.5px] font-semibold text-zinc-100 leading-snug line-clamp-2">
              {display}
            </div>
            <ProvenanceBadge kind={kind} />
          </div>
          <div className="flex items-center gap-1.5 flex-wrap text-[10px] text-zinc-500">
            {tag && <span className="uppercase tracking-wide font-semibold text-zinc-400">{tag}</span>}
            {c.page_number != null && <span>· p.{c.page_number}</span>}
            {c.speaker && <span>· {c.speaker}</span>}
          </div>
        </div>
      </div>

      {preview && (
        <div className="text-[11px] text-zinc-400 italic leading-snug line-clamp-3 mb-2 pl-7 border-l border-zinc-800 ml-2.5 pl-3">
          &ldquo;{preview}{(c.chunk_preview || "").length > 260 ? "…" : ""}&rdquo;
        </div>
      )}

      {c.uri ? (
        <a
          href={c.uri}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-[11px] font-medium text-orange-400 hover:text-orange-300 hover:underline ml-7"
          onClick={(e) => e.stopPropagation()}
        >
          <ExternalLink size={11} />
          <span>Open source{host ? ` (${host})` : ""}</span>
        </a>
      ) : (
        <div className="text-[10px] text-zinc-600 italic ml-7">source URL not available</div>
      )}
    </div>
  );
}

export default function AskAtlasChat() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, open]);

  // External components (e.g. WhyVirginiaDeep) can pre-fill the chat by
  // dispatching a CustomEvent("hyperscope-open-chat", { detail: { question } })
  // — the chat opens and the question is placed in the input box so the
  // citizen can review / edit / send.
  useEffect(() => {
    const handler = (e: Event) => {
      const ce = e as CustomEvent<{ question?: string }>;
      const q = ce.detail?.question;
      setOpen(true);
      if (q) setInput(q);
    };
    window.addEventListener("hyperscope-open-chat", handler as EventListener);
    return () =>
      window.removeEventListener(
        "hyperscope-open-chat",
        handler as EventListener,
      );
  }, []);

  const send = async (text?: string) => {
    const q = (text ?? input).trim();
    if (!q || pending) return;
    setMessages((m) => [...m, { role: "user", text: q }]);
    setInput("");
    setPending(true);
    try {
      const r = await fetch(`${BASE}/pipeline/run/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ user_question: q }),
      });
      const { job_id } = await r.json();
      // Subscribe to SSE
      const src = new EventSource(`${BASE}/pipeline/stream/${job_id}`);
      let answer = "";
      let tool_plan: string[] = [];
      let citations: Citation[] = [];
      let kind: string | undefined;
      src.addEventListener("node", (e: MessageEvent) => {
        try {
          const ev = JSON.parse(e.data);
          if (ev.status === "complete" && ev.payload?.answer) {
            const a = ev.payload.answer;
            if (typeof a === "object") {
              answer = a.answer || JSON.stringify(a);
              tool_plan = a.tool_plan || [];
              citations = Array.isArray(a.citations) ? a.citations : [];
              kind = a.kind;
            } else {
              answer = String(a);
            }
          }
        } catch (err) {
          console.error(err);
        }
      });
      src.addEventListener("end", () => {
        src.close();
        setMessages((m) => [
          ...m,
          { role: "agent", text: answer || "(no answer)", tool_plan, citations, kind },
        ]);
        setPending(false);
      });
    } catch (e) {
      console.error(e);
      setPending(false);
      setMessages((m) => [...m, { role: "agent", text: "Error reaching backend." }]);
    }
  };

  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="absolute bottom-32 right-5 z-20 bg-orange-500 hover:bg-orange-400 text-white px-4 py-3 rounded-full shadow-2xl flex items-center gap-2 transition-colors"
        aria-label="Open Ask the Atlas"
      >
        <Sparkles size={16} /> Ask the Atlas
      </button>
    );
  }

  return (
    <aside className="absolute bottom-32 right-5 z-20 w-[640px] max-w-[95vw] h-[680px] max-h-[80vh] bg-zinc-950 border border-zinc-700 rounded-xl shadow-2xl flex flex-col">
      <div className="flex items-center justify-between px-4 py-3 border-b border-zinc-800">
        <div className="flex items-center gap-2">
          <Sparkles size={16} className="text-orange-400" />
          <div>
            <div className="text-sm font-bold">Ask the Atlas</div>
            <div className="text-[10px] text-zinc-500 uppercase tracking-wider">
              Gemini 2.5 Pro · Vertex RAG · JLARC + Loudoun + PWC
            </div>
          </div>
        </div>
        <button onClick={() => setOpen(false)} className="text-zinc-400 hover:text-white">
          <X size={18} />
        </button>
      </div>

      {/* Always-visible suggested-question chip rail */}
      <div className="px-3 py-2 border-b border-zinc-800/60 bg-zinc-950">
        <div className="text-[9px] text-zinc-500 uppercase tracking-wider mb-1.5">
          Try
        </div>
        <div className="flex flex-wrap gap-1.5">
          {SUGGESTED.map((s) => (
            <button
              key={s}
              onClick={() => send(s)}
              disabled={pending}
              className="text-[10px] px-2 py-1 bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 hover:border-zinc-700 rounded-full text-zinc-300 disabled:opacity-50 transition-colors"
            >
              {s.length > 60 ? s.slice(0, 58) + "…" : s}
            </button>
          ))}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-3 text-sm">
        {messages.length === 0 && (
          <div className="text-zinc-500 mt-2 text-xs">
            Citizen-voice mode. Every answer is grounded in the JLARC 2024 report,
            Loudoun BOS materials, and PW Digital Gateway records. Pick a question
            above to start.
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "text-right" : ""}>
            <div
              className={
                m.role === "user"
                  ? "inline-block bg-orange-500 text-white px-3 py-2 rounded-lg max-w-[90%] text-left"
                  : "inline-block bg-zinc-900 text-zinc-200 px-3 py-2 rounded-lg max-w-[98%] w-full"
              }
            >
              <div className="whitespace-pre-line">{m.text}</div>
              {m.role === "agent" && m.tool_plan && m.tool_plan.length > 0 && (
                <div className="mt-2 text-[10px] text-zinc-500 font-mono flex items-center gap-1.5 flex-wrap">
                  {m.kind && (
                    <span className="text-orange-400/80">[{m.kind}]</span>
                  )}
                  tools: {m.tool_plan.join(" → ")}
                </div>
              )}
            </div>
            {m.role === "agent" && m.citations && m.citations.length > 0 && (
              <div className="mt-3 space-y-2">
                <div className="flex items-center gap-1.5 text-[10px] text-orange-300 uppercase tracking-wider font-semibold border-t border-zinc-800 pt-2">
                  <FileText size={11} />
                  Sources · {m.citations.length}
                </div>
                {m.citations.slice(0, 8).map((c, ci) => (
                  <CitationCard key={ci} c={c} idx={ci} />
                ))}
              </div>
            )}
          </div>
        ))}
        {pending && (
          <div className="flex items-center gap-2 text-zinc-500 text-xs">
            <Loader2 size={12} className="animate-spin" /> Atlas is grounding the
            answer in the corpus…
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
        className="border-t border-zinc-800 p-2 flex gap-2"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask the Atlas…"
          className="flex-1 bg-zinc-900 text-white text-sm px-3 py-2 rounded outline-none focus:ring-1 focus:ring-orange-500 placeholder-zinc-600"
        />
        <button
          type="submit"
          disabled={pending || !input.trim()}
          className="bg-orange-500 hover:bg-orange-400 disabled:opacity-50 text-white px-3 rounded transition-colors"
        >
          <Send size={14} />
        </button>
      </form>
    </aside>
  );
}
