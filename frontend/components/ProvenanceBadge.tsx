"use client";
import { CheckCircle2, BookOpen, Sparkles } from "lucide-react";

export type ProvenanceKind = "primary" | "rag" | "ai";

export default function ProvenanceBadge({ kind, label }: { kind: ProvenanceKind; label?: string }) {
  const config = {
    primary: {
      bg: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
      Icon: CheckCircle2,
      defaultLabel: "primary source",
    },
    rag: {
      bg: "bg-blue-500/20 text-blue-300 border-blue-500/40",
      Icon: BookOpen,
      defaultLabel: "RAG cited",
    },
    ai: {
      bg: "bg-orange-500/20 text-orange-300 border-orange-500/40",
      Icon: Sparkles,
      defaultLabel: "AI synthesized",
    },
  }[kind];
  const Icon = config.Icon;
  return (
    <span
      className={`inline-flex items-center gap-0.5 text-[9px] px-1 py-0.5 rounded border ${config.bg} uppercase font-semibold tracking-wide`}
      title={label || config.defaultLabel}
    >
      <Icon size={9} /> {label || config.defaultLabel}
    </span>
  );
}
