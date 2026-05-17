# Hyperscope

**An open atlas of Virginia's data center landscape — built so citizens, county staff, and developers can find common ground in the same set of facts.**

Virginia hosts ~70% of the world's hyperscale data-center capacity. Most of it is in Northern Virginia. Decisions about where the next 10 GW go affect electricity rates, groundwater, traffic, viewsheds, and county tax bases for the next 30 years — and right now those decisions get made in 4-hour Board of Supervisors meetings most residents never see.

Hyperscope pulls every public record into one map and one chat box so you can read the evidence yourself.

> Built for the **GDG Newport Beach × RocketRide Hackathon, May 16–17, 2026.** Civic-tech, MIT-licensed, no advertising, no data resale.

---

## What you can do with it

### 1. See every known data center in Virginia on one map

- **1,027 facilities** sourced from PEC NoVA web map, Baxtel sitemap, Loudoun County GIS, Prince William County GIS, FERC, and operator websites.
- Toggle **transmission proposals** + **submarine cable landings** + **county boundaries** as overlays.
- **Click any facility** → operator, MW, status (operating / under construction / proposed), parcel ID, year built, permits.
- **Time slider:** play 26 years of buildout in 10 seconds and watch the cluster spread out of Loudoun.

### 2. Read what your neighbors actually said

- **156 verbatim community concerns** extracted from real Loudoun, Prince William, Fairfax, and Warrenton public hearings by Gemini 2.5 Flash.
- Every quote is linked to its **YouTube source with timestamp** — click to verify it was said in front of a real board.
- Concerns are tagged: noise, water, power, traffic, viewshed, tax, environmental, schools.

### 3. Ask the Atlas a question

- A chat box in the bottom-right ("Ask the Atlas") that uses **Gemini 2.5 Pro grounded against a Vertex AI RAG corpus** of:
  - JLARC 2024 Data Center Study (the legislature's official report)
  - 134 Loudoun BOS documents (overlay ordinance, agendas, staff reports)
  - 13 PWC Comprehensive Plan + Digital Gateway filings
  - 230+ news articles + transcripts
  - Virginia State Corporation Commission energy-policy filings (Dominion IRP 2024, JLARC Exhibit 8)
- **Every answer cites its source chunks.** Click a citation to open the original PDF or YouTube clip.
- Sample questions:
  - *"What are the main concerns about data centers in Prince William County?"*
  - *"What did AWS commit to for the PW Digital Gateway site?"*
  - *"What does the Loudoun zoning ordinance say about noise?"*
  - *"What's Virginia's policy on residential rate protection?"*

### 4. Compare operators on a transparent scorecard

- A **Good Neighbor Index** ranks the 20 largest operators on 5 axes: water stewardship, noise/buffers, grid impact, community engagement, tax contribution.
- Every score has a **rationale** and a **source citation** — usually a JLARC page, a proffer, or a meeting minute.
- Drag the weight sliders on `/methodology` to re-rank the list with your own priorities.

### 5. Understand what each county requires

- `/counties` — 10 county cards with ordinance status (active / tightening / under review), proactiveness score, key adoption date, and direct links to the actual zoning text.
- `/county/loudoun` — full wiki on the county's data-center policy history.
- `/why-virginia` — deep research on why Virginia is the global epicenter (cables, power, history, regulation).

### 6. See the math behind energy bills

- `/growth` — charts of MW added per year, square footage built, facility count by county.
- Residential rate impact, JLARC-flagged risks, and what's on the docket at the VA State Corporation Commission.

---

## Who this is for

| You | Why it helps |
|---|---|
| **A Virginia resident** worried about your power bill, water, noise, traffic, or viewshed | Read what your supervisors heard, see who said what, check whether the operator's commitments are in writing. |
| **A county planner or BOS staffer** | Pull every proffer, every JLARC finding, every neighbor county's ordinance into one tab. Stop reading the same PDF four times. |
| **A journalist** | Sourced quotes with YouTube timestamps; primary documents one click away; no AI summaries presented as fact. |
| **A data-center developer** | Read the community sentiment you're walking into *before* the first public hearing. See what proffers neighbors accepted. |
| **A student or researcher** | Open-source data, open-source code, MIT license. Fork it. |

---

## How to use it

### If we're hosting a live demo

Just open the URL we share with you. No login. Mobile-friendly.

### If you want to run it yourself

You'll need:
- a Google Cloud project (free tier is fine for browsing — only the AI calls cost anything)
- a Google Maps API key (free for <28K loads/month)
- a Gemini API key (free tier via AI Studio)
- a YouTube Data API v3 key (free tier, 10K units/day)
- Python 3.11 + Node.js 20+

Then follow [`DEVELOPER.md`](DEVELOPER.md) — it walks through every step from key creation to local `npm run dev`.

> Hyperscope is **completely public-record data**. Nothing here is scraped from behind a login. All sources are linked.

---

## What Hyperscope is not

- ❌ **Not a recommendation engine.** Clicking on empty land doesn't mean we think a data center belongs there.
- ❌ **Not an AI verdict.** Every score has a citation; we show the work.
- ❌ **Not a substitute for your county's public hearings.** Show up. Comment. Vote.
- ❌ **Not affiliated with any operator, advocacy group, or county.** Built independently for the hackathon.

---

## Sources we trust

- **JLARC 2024 Data Center Study** — the Virginia legislature's official 240-page review.
- **Piedmont Environmental Council** — NoVA data-center web map (265 facilities).
- **Loudoun + Prince William County GIS** — live FeatureServer feeds.
- **Sierra Club Virginia** — local guidelines for data center siting.
- **Baxtel** — most complete Virginia inventory we've found.
- **VAco + County BOS minutes / Granicus archives** — primary public records.
- **Virginia SCC** — Dominion IRP 2024, rate-class docket filings.
- **Shovels.ai blog** (citation only) — permit-trend statistics.

Every fact in the app is one click from one of these.

---

## Privacy + safety

- No user accounts. No cookies beyond what Vercel/Cloud Run set for hosting.
- No analytics that track individuals.
- No PII. Every name in the app is a public official or a verifiable public-meeting speaker.
- **API keys** for hosted deployments are kept in environment variables, never committed. See [`SECURITY-NOTES.md`](SECURITY-NOTES.md).

---

## Feedback + bug reports

Open an issue on this repo, or email the maintainer (linked in the GitHub profile).

If you find a quote misattributed, a citation broken, or an operator score that doesn't match the source, **please tell us** — fixing those is the whole point.

---

## License

MIT. Use it, fork it, build on it. The data is public record; the code is public domain in spirit. Attribution appreciated but not required.

---

## Credits

Built with:
- **Google Antigravity IDE** + **RocketRide** pipeline framework
- **Gemini 2.5 Pro / Flash / Flash-Lite** (Google AI Studio + Vertex AI)
- **Vertex AI RAG Engine**
- **Claude Opus 4.7** (Anthropic) for synthesis voice
- **Google Maps Platform**
- **YouTube Data API v3**
- **Cloud Run** + **Vercel** hosting
- **Next.js 16** + **FastAPI** + **SQLite**

🤖 Most of the heavy lifting was done by AI agents under human direction during the hackathon weekend. We are honest about that.
