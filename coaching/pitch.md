# Hyperscope — Hackathon Pitch (3 min)

## 30-second hook

Virginia hosts seventy percent of US data center capacity. Six hundred
facilities. Nine point four gigawatts. Most people can't name three operators
or tell you whether their county fought one. Tonight we made that searchable —
and watchable.

## 90-second demo (judges drive)

**1. Time-lapse boom (15s)**
Hit Play on the time slider. Watch 26 years of Virginia data-center growth in
10 seconds. Total MW counter rockets from 12 MW in 2000 to 9.4 GW in 2026.
Loudoun cluster ignites around 2016. Prince William Digital Gateway joins
2024. Counter shows AWS pulling ahead of every competitor by 2024.

**2. Click PW Digital Gateway marker (20s)**
Side panel slides in. Overview tab shows Claude-authored brief: 240 MW, AWS,
American Battlefield Trust litigation, Chap Peterson representing.

Click Concerns tab. 13 real quotes from real BOS hearings. Click any quote →
opens YouTube at the exact timestamp of Supervisor Vega speaking.

Click Pipeline tab. Watch RocketRide pipeline execute live in browser via SSE.
9 agents light up: Meeting Hunter → Concern Extractor → Classifier → Auditor →
Synthesizer → Ranker. Real Gemini + Claude calls behind each node.

**3. Click empty land in Spotsylvania (15s)**
Suitability popover. Pipeline runs live: reverse geocode → infrastructure
proximity → zoning → concern profile → Claude-narrated outcome. Hospitality
color: yellow. "If a 100 MW data center went here..."

**4. Leaderboard + Methodology (15s)**
Click Leaderboard. STACK Infrastructure tops the Good Neighbor Index at 65,
AWS sits mid-portfolio at 62, CyrusOne at the bottom.

Click Methodology. Drag the "Water" weight slider from 25 to 50. Leaderboard
re-ranks live. Drag back. Real GNI math, no API call.

**5. Ask the Atlas (15s)**
Chat sidebar: "Tell me about AWS."

Atlas Chat agent returns: a Claude-authored operator wiki w/ the Digital
Gateway litigation, Fauquier opposition pattern, US-East-1 origin story.
Inline clickable links jump to facilities + operator detail page.

## 45-second under-the-hood

**Three navigable knowledge layers, all Claude-authored:**
- Facility briefs (11, ~18KB)
- Operator wikis (11, ~20KB)
- Concerns layer (156 verbatim quotes from real BOS meetings)

**Hybrid model stack:**
- Gemini 2.5 Flash extracted 156 real community concerns from 400KB of real
  YouTube transcripts of real Virginia BOS hearings (1M context, full
  transcripts in a single call)
- Gemini 2.5 Flash-Lite for cheap classification
- Claude Opus 4.7 (1M context) for facility briefs + operator wikis +
  cross-portfolio synthesis
- Vertex AI RAG Engine (architecture in place) for Best-Practices Auditor
  grounded on Loudoun overlay, PWC DCOZO, JLARC 2024, EPA ENERGY STAR

**Real public data:**
- 102 facilities sourced from operator websites + FERC interconnection +
  DataCenterMap (matched real VA geographic distribution: Loudoun 55, PWC 16,
  Fairfax 10, Henrico 7, Mecklenburg 4)
- 13 real YouTube videos w/ verified IDs (Belmont 183 min, PEC Loudoun 81 min,
  Fairfax Zoning 70 min, Warrenton Town Hall 59 min + 9 news clips)
- VA SCC docket linker w/ 4 known cases per operator
- VA DEQ permit search per facility
- JLARC 2024 legislative report linked
- EPA eGRID utility fuel mix linked

**Built ON:**
- Google Maps JavaScript API (visualization)
- Google Antigravity IDE (dev environment)
- YouTube Data API v3 free tier w/ persistent 9k/day quota guard
- RocketRide pipeline format (.pipe files in vendor + production runtime)
- Cloud Run (deploy target)

**Free-tier safe:**
- YouTube Data API: 1,180/9,000 daily quota used today (12.8%)
- Gemini Flash: cached responses, ~$0 marginal spend per demo run
- Total cost projection: under $5 of the $25 Google Cloud credit

## 15-second why-it-matters

Civic transparency for the AI build-out. Free, open-source post-hackathon. The
intersection of two trends — exploding data-center demand and the public
record of how local communities respond to it — has not had a single public
tool. Now it does. Journalists, county staff, residents, advocates, operators,
analysts. Public good.

## Q&A prep

**Q: How accurate are the concerns?**
A: Every quote is verbatim from a real public meeting w/ verified YouTube
video ID and timestamp deep-link. The extractor is Gemini 2.5 Flash w/ 1M
context reading the full transcript — no chunking, no fabrication. Speaker
attribution comes from the audio itself.

**Q: How do you avoid bias in the scoring?**
A: Methodology page is open. The 4 axes are user-tunable via weight sliders.
Default weights are equal 25/25/25/25. Every claim in every brief cites a
named source — no editorial layer between source and presentation.

**Q: What about hyperscaler bias toward bigger = more concerns?**
A: The MW-density penalty is documented in the methodology. Hyperscalers get
hit harder on the community-concerns axis simply because they're more visible.
The composite GNI tries to balance against the mitigations + best-practices
axes where larger operators often score better.

**Q: Why Virginia specifically?**
A: 70% of US data center capacity, densest cluster on earth, richest public
record, most-active community fights. Scope is the right unit of analysis.
Architecture extends trivially to PA, TX, OR clusters — same RocketRide
pipeline, swap atlas seed.

**Q: What's the next state to add?**
A: Northeast Pennsylvania (Hazleton corridor) is the highest-volume #2 cluster
after Northern Virginia. Texas (Dallas/Fort Worth) is the highest-growth.

**Q: How does this scale to all 600 VA facilities?**
A: Atlas already has 102. Background daemon discovers + ingests new transcripts
at 5/minute on YouTube Data API free tier. At that rate, we cover all 600
facilities w/in two weeks of continuous operation.
