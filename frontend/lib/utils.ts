import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatMW(mw: number | null | undefined): string {
  if (!mw) return "—";
  if (mw >= 1000) return `${(mw / 1000).toFixed(1)} GW`;
  return `${mw.toFixed(0)} MW`;
}

export function categoryLabel(cat: string): string {
  return cat.replace("-", " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function categoryColor(cat: string): string {
  const map: Record<string, string> = {
    water: "#2196F3",
    noise: "#FF9800",
    traffic: "#F44336",
    power: "#9C27B0",
    tax: "#4CAF50",
    viewshed: "#795548",
    "land-use": "#607D8B",
    transparency: "#E91E63",
    health: "#00BCD4",
    other: "#9E9E9E",
  };
  return map[cat] || "#9E9E9E";
}
