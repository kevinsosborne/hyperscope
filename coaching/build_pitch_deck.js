// Hyperscope — 3-min pitch + demo deck
// Run: node build_pitch_deck.js
// Output: Hyperscope-Pitch.pptx in this directory.

const pptxgen = require("pptxgenjs");

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9";
pres.author = "Kevin Osborne";
pres.title = "Hyperscope — Virginia Data Center Citizen Atlas";
pres.subject = "Google + RocketRide Hackathon 2026";

// Color palette: Midnight Executive + hackathon-brand orange
const NAVY = "0F172A";       // background dark
const SLATE = "1E293B";      // card dark
const ORANGE = "FF6B35";     // brand accent (matches frontend)
const ORANGE_DIM = "F97316";
const WHITE = "FFFFFF";
const MUTED = "CBD5E1";      // brighter slate-300 for body text on dark
const SUBTLE = "94A3B8";     // slate-400 for footers (kept slightly muted)
const EMERALD = "10B981";    // citizen / committed
const AMBER = "F59E0B";      // ratepayer / caution
const PURPLE = "A78BFA";     // AI accent
const BLUE = "60A5FA";       // policy (brighter blue-400)
const SLIDE_H = 5.625;       // LAYOUT_16x9 height

// ──────────────────────────────────────────────────────────
// Slide 1 — Title (10 sec)
// ──────────────────────────────────────────────────────────
{
  const s = pres.addSlide();
  s.background = { color: NAVY };

  // Left orange accent bar (full height)
  s.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.4, h: SLIDE_H, fill: { color: ORANGE }, line: { color: ORANGE }
  });

  s.addText("HYPERSCOPE", {
    x: 0.9, y: 1.4, w: 8.5, h: 0.9,
    fontFace: "Arial Black", fontSize: 60, color: WHITE, bold: true,
    charSpacing: 4,
  });
  s.addText("A bridge between citizens and data-center developers", {
    x: 0.9, y: 2.3, w: 8.5, h: 0.5,
    fontFace: "Calibri", fontSize: 22, color: ORANGE, italic: true,
  });
  s.addText("Shared facts. Shared sources. Better middle ground. Hyperscope unifies the public record so both sides argue from the same evidence — not past each other.", {
    x: 0.9, y: 2.95, w: 8.5, h: 0.8,
    fontFace: "Calibri", fontSize: 14, color: MUTED,
  });

  // Bottom-row badges (4 evenly sized, all fit within slide width)
  const badgeY = 4.45;
  const badges = [
    { text: "RocketRide", color: ORANGE },
    { text: "Antigravity IDE", color: BLUE },
    { text: "Gemini 2.5 Pro + Vertex RAG", color: PURPLE },
    { text: "Cloud Run · us-east5", color: EMERALD },
  ];
  const badgeW = 2.05;
  const badgeGap = 0.12;
  const badgeTotalW = badges.length * badgeW + (badges.length - 1) * badgeGap;
  let bx = 0.9 + (8.5 - badgeTotalW) / 2;
  badges.forEach((b) => {
    s.addShape(pres.shapes.RECTANGLE, {
      x: bx, y: badgeY, w: badgeW, h: 0.42,
      fill: { color: SLATE }, line: { color: b.color, width: 1 },
    });
    s.addText(b.text, {
      x: bx, y: badgeY, w: badgeW, h: 0.42,
      fontFace: "Calibri", fontSize: 10, color: b.color, bold: true,
      align: "center", valign: "middle", margin: 0,
    });
    bx += badgeW + badgeGap;
  });

  s.addText("Kevin Osborne · 2026 Google + RocketRide Hackathon", {
    x: 0.9, y: 5.05, w: 8.5, h: 0.3,
    fontFace: "Calibri", fontSize: 11, color: SUBTLE, italic: true,
  });
}

// ──────────────────────────────────────────────────────────
// Slide 2 — The problem (25 sec)
// ──────────────────────────────────────────────────────────
{
  const s = pres.addSlide();
  s.background = { color: NAVY };

  s.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.15, h: SLIDE_H, fill: { color: ORANGE }, line: { color: ORANGE }
  });

  s.addText("Both sides are flying blind", {
    x: 0.6, y: 0.4, w: 9, h: 0.55,
    fontFace: "Arial Black", fontSize: 32, color: WHITE, bold: true, margin: 0,
  });

  // 3 big stat cards
  const stats = [
    { val: "~70%", label: "of US data center capacity sits in Virginia", color: ORANGE },
    { val: "1,239", label: "VA permits Jul-24–Jul-25\n(80.4% of US, Shovels.ai)", color: AMBER },
    { val: "$14–$37", label: "/mo projected residential\nbill rise by 2040 (JLARC)", color: PURPLE },
  ];
  let cx = 0.6;
  stats.forEach((st) => {
    const w = 2.95;
    s.addShape(pres.shapes.RECTANGLE, {
      x: cx, y: 1.1, w, h: 1.55, fill: { color: SLATE },
      line: { color: st.color, width: 2 },
    });
    s.addText(st.val, {
      x: cx, y: 1.2, w, h: 0.75,
      fontFace: "Arial Black", fontSize: 38, color: st.color, bold: true,
      align: "center", margin: 0,
    });
    s.addText(st.label, {
      x: cx, y: 1.95, w, h: 0.65,
      fontFace: "Calibri", fontSize: 11, color: MUTED,
      align: "center", margin: 0,
    });
    cx += w + 0.15;
  });

  // 2-column "both sides flying blind"
  s.addShape(pres.shapes.RECTANGLE, {
    x: 0.6, y: 3.0, w: 4.4, h: 2.05, fill: { color: SLATE }, line: { color: ORANGE, width: 1 },
  });
  s.addShape(pres.shapes.RECTANGLE, {
    x: 0.6, y: 3.0, w: 4.4, h: 0.4, fill: { color: ORANGE }, line: { color: ORANGE },
  });
  s.addText("CITIZENS can't access", {
    x: 0.6, y: 3.0, w: 4.4, h: 0.4,
    fontFace: "Calibri", fontSize: 12, color: NAVY, bold: true, align: "center", valign: "middle", margin: 0,
  });
  s.addText([
    { text: "Concerns hidden in 30+ hours of BOS YouTube meetings", options: { bullet: true, breakLine: true, color: WHITE } },
    { text: "Ordinance text scattered across 134 county sites", options: { bullet: true, breakLine: true, color: WHITE } },
    { text: "Proffers buried in 4,000-page CPA staff reports", options: { bullet: true, breakLine: true, color: WHITE } },
    { text: "State policy split across SCC + JLARC + GA bills + IRPs", options: { bullet: true, color: WHITE } },
  ], {
    x: 0.75, y: 3.5, w: 4.15, h: 1.55,
    fontFace: "Calibri", fontSize: 11.5, color: WHITE, paraSpaceAfter: 4, margin: 0,
  });

  s.addShape(pres.shapes.RECTANGLE, {
    x: 5.15, y: 3.0, w: 4.4, h: 2.05, fill: { color: SLATE }, line: { color: BLUE, width: 1 },
  });
  s.addShape(pres.shapes.RECTANGLE, {
    x: 5.15, y: 3.0, w: 4.4, h: 0.4, fill: { color: BLUE }, line: { color: BLUE },
  });
  s.addText("DEVELOPERS can't read the room", {
    x: 5.15, y: 3.0, w: 4.4, h: 0.4,
    fontFace: "Calibri", fontSize: 12, color: NAVY, bold: true, align: "center", valign: "middle", margin: 0,
  });
  s.addText([
    { text: "No real-time pulse on which counties tightened ordinances", options: { bullet: true, breakLine: true, color: WHITE } },
    { text: "Surprise 27-hour BOS hearings + American Battlefield Trust suits", options: { bullet: true, breakLine: true, color: WHITE } },
    { text: "Can't see which mitigations other operators committed to", options: { bullet: true, breakLine: true, color: WHITE } },
    { text: "Inconsistent best-practice baselines across 134 jurisdictions", options: { bullet: true, color: WHITE } },
  ], {
    x: 5.3, y: 3.5, w: 4.15, h: 1.55,
    fontFace: "Calibri", fontSize: 11.5, color: WHITE, paraSpaceAfter: 4, margin: 0,
  });

  s.addText("Same facts. Two information silos. No shared source of truth → litigation, withdrawn applications, ratepayer revolt.", {
    x: 0.6, y: 5.2, w: 9, h: 0.35,
    fontFace: "Calibri", fontSize: 12, color: ORANGE, italic: true, margin: 0,
  });
}

// ──────────────────────────────────────────────────────────
// Slide 3 — The solution (20 sec)
// ──────────────────────────────────────────────────────────
{
  const s = pres.addSlide();
  s.background = { color: NAVY };

  s.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.15, h: SLIDE_H, fill: { color: ORANGE }, line: { color: ORANGE }
  });

  s.addText("Hyperscope unifies the public record", {
    x: 0.6, y: 0.4, w: 9, h: 0.55,
    fontFace: "Arial Black", fontSize: 28, color: WHITE, bold: true, margin: 0,
  });
  s.addText("Every fact links to its primary source. Verify, don't just trust.", {
    x: 0.6, y: 0.95, w: 9, h: 0.35,
    fontFace: "Calibri", fontSize: 14, color: ORANGE, italic: true, margin: 0,
  });

  // 2x3 grid of feature cards
  const grid = [
    { val: "1,027", label: "VA facilities mapped",       sub: "Baxtel × PEC × Loudoun GIS × curated",        color: ORANGE },
    { val: "20",    label: "counties scored",            sub: "10-axis proactiveness rubric per county",     color: EMERALD },
    { val: "258",   label: "docs in Vertex RAG corpus",  sub: "JLARC + Loudoun BOS + PWC CPA + news",       color: PURPLE },
    { val: "741",   label: "verbatim citizen quotes",    sub: "deep-linked to YouTube speaker timestamps",   color: AMBER },
    { val: "742",   label: "news articles indexed",      sub: "Inside Climate, Virginia Mercury, WaPo, AP",  color: BLUE },
    { val: "33",    label: "Gemini-grounded Why-VA facts",sub: "every URL HTTP-200 verified",               color: ORANGE_DIM },
  ];
  const cols = 3, cellW = 2.95, cellH = 1.6, gx = 0.6, gy = 1.5, gap = 0.15;
  grid.forEach((g, i) => {
    const col = i % cols, row = Math.floor(i / cols);
    const x = gx + col * (cellW + gap), y = gy + row * (cellH + gap);
    s.addShape(pres.shapes.RECTANGLE, {
      x, y, w: cellW, h: cellH, fill: { color: SLATE }, line: { color: g.color, width: 1 },
    });
    s.addShape(pres.shapes.RECTANGLE, {
      x, y, w: 0.08, h: cellH, fill: { color: g.color }, line: { color: g.color },
    });
    s.addText(g.val, {
      x: x + 0.15, y: y + 0.1, w: cellW - 0.2, h: 0.55,
      fontFace: "Arial Black", fontSize: 30, color: g.color, bold: true, margin: 0,
    });
    s.addText(g.label, {
      x: x + 0.15, y: y + 0.65, w: cellW - 0.2, h: 0.35,
      fontFace: "Calibri", fontSize: 13, color: WHITE, bold: true, margin: 0,
    });
    s.addText(g.sub, {
      x: x + 0.15, y: y + 1.0, w: cellW - 0.2, h: 0.5,
      fontFace: "Calibri", fontSize: 10, color: MUTED, margin: 0,
    });
  });

  s.addText("your-app.run.app", {
    x: 0.6, y: 5.25, w: 9, h: 0.25,
    fontFace: "Consolas", fontSize: 10, color: MUTED, margin: 0,
  });
}

// ──────────────────────────────────────────────────────────
// Slide 4 — Demo flow (45 sec)
// ──────────────────────────────────────────────────────────
{
  const s = pres.addSlide();
  s.background = { color: NAVY };

  s.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.15, h: SLIDE_H, fill: { color: ORANGE }, line: { color: ORANGE }
  });

  s.addText("Live demo — 4 clicks, 45 seconds", {
    x: 0.6, y: 0.4, w: 9, h: 0.55,
    fontFace: "Arial Black", fontSize: 28, color: WHITE, bold: true, margin: 0,
  });

  // 4 numbered demo steps as horizontal flow
  const steps = [
    {
      n: "1", title: "Click PW Digital Gateway",
      body: "559 verbatim BOS quotes load. Click Chap Peterson quote → opens YouTube at exact timestamp.",
      color: ORANGE,
    },
    {
      n: "2", title: "Watch RocketRide pipeline",
      body: "10 agent nodes light up: Concern Extractor → Best-Practices Auditor → Synthesizer. Real Gemini calls.",
      color: PURPLE,
    },
    {
      n: "3", title: "Ask Atlas (Gemini + RAG)",
      body: "\"What does Loudoun zoning say about noise?\" → 3-paragraph grounded answer w/ chunk-level citations.",
      color: BLUE,
    },
    {
      n: "4", title: "Verify the ordinance",
      body: "Click /counties → Loudoun → direct link to Zoning Ordinance §5.05 + March 2025 amendment.",
      color: EMERALD,
    },
  ];
  let dy = 1.2;
  steps.forEach((st) => {
    // Big number on left
    s.addShape(pres.shapes.RECTANGLE, {
      x: 0.6, y: dy, w: 0.8, h: 0.85,
      fill: { color: SLATE }, line: { color: st.color, width: 2 },
    });
    s.addText(st.n, {
      x: 0.6, y: dy, w: 0.8, h: 0.85,
      fontFace: "Arial Black", fontSize: 38, color: st.color, bold: true,
      align: "center", valign: "middle", margin: 0,
    });
    // Title + body
    s.addText(st.title, {
      x: 1.55, y: dy + 0.05, w: 7.8, h: 0.4,
      fontFace: "Calibri", fontSize: 17, color: WHITE, bold: true, margin: 0,
    });
    s.addText(st.body, {
      x: 1.55, y: dy + 0.45, w: 7.8, h: 0.4,
      fontFace: "Calibri", fontSize: 12, color: MUTED, margin: 0,
    });
    dy += 1.0;
  });

  s.addText("→ Every quote, score, and ordinance link is a verifiable primary source.", {
    x: 0.6, y: 5.25, w: 9, h: 0.3,
    fontFace: "Calibri", fontSize: 12, color: ORANGE, italic: true, margin: 0,
  });
}

// ──────────────────────────────────────────────────────────
// Slide 5 — How AI is core (30 sec)
// ──────────────────────────────────────────────────────────
{
  const s = pres.addSlide();
  s.background = { color: NAVY };

  s.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.15, h: SLIDE_H, fill: { color: PURPLE }, line: { color: PURPLE }
  });

  s.addText("AI is the spine, not a sprinkle", {
    x: 0.6, y: 0.4, w: 9, h: 0.55,
    fontFace: "Arial Black", fontSize: 28, color: WHITE, bold: true, margin: 0,
  });
  s.addText("RocketRide orchestrates 10 agents across Gemini 2.5 Pro/Flash + Vertex RAG + Claude.", {
    x: 0.6, y: 0.95, w: 9, h: 0.35,
    fontFace: "Calibri", fontSize: 13, color: PURPLE, italic: true, margin: 0,
  });

  // Left column: pipeline
  s.addText("RocketRide facility pipeline (.pipe in Antigravity)", {
    x: 0.6, y: 1.45, w: 4.4, h: 0.3,
    fontFace: "Calibri", fontSize: 12, color: ORANGE, bold: true, margin: 0,
  });
  s.addShape(pres.shapes.RECTANGLE, {
    x: 0.6, y: 1.78, w: 4.4, h: 3.0, fill: { color: SLATE }, line: { color: SLATE },
  });
  s.addText([
    { text: "N1  Atlas Lookup ", options: { color: MUTED, breakLine: true } },
    { text: "N2  Meeting Hunter ", options: { color: WHITE, bold: true, breakLine: true } },
    { text: "       └ Gemini Flash", options: { color: PURPLE, breakLine: true } },
    { text: "N3  Transcripts Fetch", options: { color: WHITE, bold: true, breakLine: true } },
    { text: "N4  News Fetch ", options: { color: WHITE, bold: true, breakLine: true } },
    { text: "N5  Concern Extractor", options: { color: WHITE, bold: true, breakLine: true } },
    { text: "       └ Gemini 2.5 Flash (1M ctx)", options: { color: PURPLE, breakLine: true } },
    { text: "N6  Concern Classifier", options: { color: WHITE, bold: true, breakLine: true } },
    { text: "N7  (Mitigation tracker — removed)", options: { color: SUBTLE, italic: true, breakLine: true } },
    { text: "N8  Best-Practices Auditor", options: { color: WHITE, bold: true, breakLine: true } },
    { text: "       └ Gemini 2.5 Pro + Vertex RAG", options: { color: PURPLE, breakLine: true } },
    { text: "N9  Facility Synthesizer", options: { color: WHITE, bold: true, breakLine: true } },
    { text: "N10 Operator Ranker (Claude Opus)", options: { color: WHITE, bold: true } },
  ], {
    x: 0.75, y: 1.85, w: 4.2, h: 2.9,
    fontFace: "Consolas", fontSize: 10.5, color: WHITE, margin: 0, paraSpaceAfter: 1,
  });

  // Right column: 6 agents that ran offline
  s.addText("6 Gemini agents built this corpus (offline)", {
    x: 5.2, y: 1.45, w: 4.4, h: 0.3,
    fontFace: "Calibri", fontSize: 12, color: ORANGE, bold: true, margin: 0,
  });
  s.addShape(pres.shapes.RECTANGLE, {
    x: 5.2, y: 1.78, w: 4.4, h: 3.0, fill: { color: SLATE }, line: { color: SLATE },
  });
  s.addText([
    { text: "Why-Virginia Deep Research ", options: { bold: true, color: WHITE, breakLine: true } },
    { text: "    Gemini 2.5 Pro + Google Search → 33 facts × 7 themes, 33/33 URL-verified", options: { color: MUTED, breakLine: true } },
    { text: "Ordinance Discovery ", options: { bold: true, color: WHITE, breakLine: true } },
    { text: "    20 county codes resolved + scored vs 10-axis rubric", options: { color: MUTED, breakLine: true } },
    { text: "Transcript Re-attribution ", options: { bold: true, color: WHITE, breakLine: true } },
    { text: "    Flash classifier moved 21 meetings to correct facilities", options: { color: MUTED, breakLine: true } },
    { text: "Citation Matcher ", options: { bold: true, color: WHITE, breakLine: true } },
    { text: "    Flash mapped 145 news URLs → facility records", options: { color: MUTED, breakLine: true } },
    { text: "News RAG Ingest ", options: { bold: true, color: WHITE, breakLine: true } },
    { text: "    84 articles indexed in Vertex RAG w/ source filters", options: { color: MUTED, breakLine: true } },
    { text: "VA Policy RAG Ingest ", options: { bold: true, color: WHITE, breakLine: true } },
    { text: "    24 authoritative PDFs (JLARC, SCC, PJM, Sierra Club)", options: { color: MUTED } },
  ], {
    x: 5.35, y: 1.85, w: 4.2, h: 2.9,
    fontFace: "Calibri", fontSize: 10.5, color: MUTED, margin: 0, paraSpaceAfter: 1,
  });

  s.addText("AskAtlas grounds every answer in this corpus — no hallucinated facts.", {
    x: 0.6, y: 4.95, w: 9, h: 0.35,
    fontFace: "Calibri", fontSize: 12, color: PURPLE, italic: true, bold: true, margin: 0,
  });
  s.addText("258 docs · LOUDOUN_ (136) · NEWS_ (84) · VA_POLICY_ (24) · PWC_ (13) · JLARC (1)", {
    x: 0.6, y: 5.27, w: 9, h: 0.3,
    fontFace: "Consolas", fontSize: 10, color: MUTED, margin: 0,
  });
}

// ──────────────────────────────────────────────────────────
// Slide 6 — Cross-verified sources (15 sec)
// ──────────────────────────────────────────────────────────
{
  const s = pres.addSlide();
  s.background = { color: NAVY };

  s.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.15, h: SLIDE_H, fill: { color: ORANGE }, line: { color: ORANGE }
  });

  s.addText("Every claim cross-verified across primary sources", {
    x: 0.6, y: 0.4, w: 9, h: 0.55,
    fontFace: "Arial Black", fontSize: 26, color: WHITE, bold: true, margin: 0,
  });

  // 3 columns by perspective
  const cols = [
    {
      title: "Industry view",
      color: BLUE,
      items: [
        "VEDP — Going Below + DC brief",
        "Shovels.ai permit trends",
        "Baxtel facility catalog",
        "TeleGeography submarine cables",
        "Dominion 2024 IRP",
        "Microsoft / Meta / AWS ESG PDFs",
      ],
    },
    {
      title: "Regulator + legislator view",
      color: EMERALD,
      items: [
        "JLARC 2024 Report 598 (134 pp)",
        "SCC Case PUR-2025-00058 (GS-5)",
        "VA Admin Code 9VAC5-80 (DEQ)",
        "PJM 2025/26 Base Auction Report",
        "VA General Assembly bills (SB-253)",
        "AG Office of Consumer Counsel",
      ],
    },
    {
      title: "Citizen + advocacy view",
      color: ORANGE,
      items: [
        "Sierra Club VA — Local Guidelines",
        "Sierra Club Unconstrained Demand PDF",
        "VACo Loudoun Brief (Mike Turner)",
        "PEC GIS + civic engagement points",
        "American Battlefield Trust",
        "BOS / PC meeting transcripts (Granicus)",
      ],
    },
  ];
  const colW = 2.95, gap = 0.15, yTop = 1.25, yH = 3.6;
  let x = 0.6;
  cols.forEach((c) => {
    s.addShape(pres.shapes.RECTANGLE, {
      x, y: yTop, w: colW, h: yH, fill: { color: SLATE }, line: { color: c.color, width: 1 },
    });
    s.addShape(pres.shapes.RECTANGLE, {
      x, y: yTop, w: colW, h: 0.45, fill: { color: c.color }, line: { color: c.color },
    });
    s.addText(c.title, {
      x: x, y: yTop, w: colW, h: 0.45,
      fontFace: "Calibri", fontSize: 13, color: NAVY, bold: true,
      align: "center", valign: "middle", margin: 0,
    });
    s.addText(
      c.items.map((it, i) => ({
        text: it,
        options: { bullet: true, breakLine: i < c.items.length - 1, color: WHITE },
      })),
      {
        x: x + 0.15, y: yTop + 0.55, w: colW - 0.3, h: yH - 0.6,
        fontFace: "Calibri", fontSize: 11.5, color: WHITE, margin: 0, paraSpaceAfter: 3,
      }
    );
    x += colW + gap;
  });

  s.addText("220 of 230 URLs HTTP-200 verified. 10 anti-bot 403s browser-verified via WebFetch. Provenance manifest in county_data.json.", {
    x: 0.6, y: 5.05, w: 9, h: 0.4,
    fontFace: "Calibri", fontSize: 11, color: MUTED, italic: true, margin: 0,
  });
}

// ──────────────────────────────────────────────────────────
// Slide 7 — Citizen impact (20 sec)
// ──────────────────────────────────────────────────────────
{
  const s = pres.addSlide();
  s.background = { color: NAVY };

  s.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.15, h: SLIDE_H, fill: { color: EMERALD }, line: { color: EMERALD }
  });

  s.addText("Why this matters for a Virginia citizen", {
    x: 0.6, y: 0.4, w: 9, h: 0.55,
    fontFace: "Arial Black", fontSize: 28, color: WHITE, bold: true, margin: 0,
  });
  s.addText("4 things a resident can do in under 5 minutes — every fact tied to a primary source.", {
    x: 0.6, y: 0.95, w: 9, h: 0.35,
    fontFace: "Calibri", fontSize: 13, color: EMERALD, italic: true, margin: 0,
  });

  const acts = [
    { title: "See real $$", body: "Tax revenue → county budget (Loudoun: $895M/yr = 38% of general fund). Capex + jobs estimates per facility. Industry comp vs operator commitments side-by-side." },
    { title: "Hear the neighbors", body: "Verbatim quotes from BOS hearings, deep-linked to YouTube at the exact timestamp the speaker said it. 741 quotes total." },
    { title: "Verify the ordinance", body: "Direct links to the actual zoning §5.05 text. Compare your county to Sierra Club + VACo + JLARC best practice (proactiveness score)." },
    { title: "Ask grounded questions", body: "AskAtlas chats with the 258-doc Vertex RAG corpus. Every answer cites its source chunk." },
  ];
  const cw = 4.55, gap = 0.18, lx = 0.6, ly = 1.5, ch = 1.7;
  acts.forEach((a, i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = lx + col * (cw + gap), y = ly + row * (ch + gap);
    s.addShape(pres.shapes.RECTANGLE, {
      x, y, w: cw, h: ch, fill: { color: SLATE }, line: { color: EMERALD, width: 1 },
    });
    s.addText(a.title, {
      x: x + 0.18, y: y + 0.15, w: cw - 0.3, h: 0.4,
      fontFace: "Calibri", fontSize: 16, color: EMERALD, bold: true, margin: 0,
    });
    s.addText(a.body, {
      x: x + 0.18, y: y + 0.58, w: cw - 0.3, h: ch - 0.6,
      fontFace: "Calibri", fontSize: 12, color: WHITE, margin: 0,
    });
  });

  s.addText("Open source · extends trivially to PA, TX, OR data-center clusters · same pipeline.", {
    x: 0.6, y: 5.2, w: 9, h: 0.3,
    fontFace: "Calibri", fontSize: 11, color: ORANGE, italic: true, margin: 0,
  });
}

// ──────────────────────────────────────────────────────────
// Slide 8 — Close + URL (15 sec, room for Q&A)
// ──────────────────────────────────────────────────────────
{
  const s = pres.addSlide();
  s.background = { color: NAVY };

  s.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.4, h: 5.625, fill: { color: ORANGE }, line: { color: ORANGE }
  });

  s.addText("Try it live", {
    x: 0.9, y: 0.5, w: 8.5, h: 0.6,
    fontFace: "Arial Black", fontSize: 36, color: WHITE, bold: true, margin: 0,
  });

  // URL card
  s.addShape(pres.shapes.RECTANGLE, {
    x: 0.9, y: 1.3, w: 8.3, h: 1.0,
    fill: { color: SLATE }, line: { color: ORANGE, width: 2 },
  });
  s.addText("your-app.run.app", {
    x: 0.9, y: 1.3, w: 8.3, h: 1.0,
    fontFace: "Consolas", fontSize: 22, color: ORANGE, bold: true,
    align: "center", valign: "middle", margin: 0,
  });

  // Scoring criteria callout (judge-friendly)
  s.addText("How Hyperscope scores against the rubric", {
    x: 0.9, y: 2.55, w: 8.5, h: 0.4,
    fontFace: "Calibri", fontSize: 16, color: WHITE, bold: true, margin: 0,
  });

  const rubric = [
    { k: "Impact",       v: "Solves real $1B+/yr civic transparency gap. 1,027 facilities × 134 counties.", c: EMERALD },
    { k: "Innovation",    v: "First citizen-facing RAG-grounded atlas tying BOS transcripts to ordinances to rate-case policy.", c: PURPLE },
    { k: "Execution",     v: "Live on Cloud Run rev 15. 258 RAG docs. 17+ commits. 6 Gemini agents. End-to-end working.", c: ORANGE },
    { k: "Use of AI",     v: "AI is the spine — RocketRide pipeline + Vertex RAG + Gemini 2.5 Pro/Flash + Claude Opus.", c: BLUE },
    { k: "Presentation",  v: "Click PW Digital Gateway, watch the agents fire, ask the atlas, verify the ordinance. 4 clicks.", c: AMBER },
  ];
  let ry = 2.9;
  rubric.forEach((r) => {
    s.addShape(pres.shapes.RECTANGLE, {
      x: 0.9, y: ry, w: 1.5, h: 0.36,
      fill: { color: r.c }, line: { color: r.c },
    });
    s.addText(r.k, {
      x: 0.9, y: ry, w: 1.5, h: 0.36,
      fontFace: "Calibri", fontSize: 12, color: NAVY, bold: true,
      align: "center", valign: "middle", margin: 0,
    });
    s.addText(r.v, {
      x: 2.5, y: ry, w: 7.0, h: 0.36,
      fontFace: "Calibri", fontSize: 12, color: WHITE, valign: "middle", margin: 0,
    });
    ry += 0.4;
  });

  s.addText("Q&A — fire away.", {
    x: 0.9, y: 5.05, w: 8.5, h: 0.3,
    fontFace: "Calibri", fontSize: 14, color: ORANGE, italic: true, bold: true, margin: 0,
  });
}

pres.writeFile({ fileName: "Hyperscope-Pitch.pptx" }).then((f) => {
  console.log("wrote:", f);
});
