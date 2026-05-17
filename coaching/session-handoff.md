# Hyperscope — Session Handoff (Day 1 evening → next session)

For the next Claude session. Read this first.

## ⚡ LATEST STATE (most-recent updates at top)

### Day 3 final — SHIPPED (backend rev 00012-cp2, frontend rev 00015-ckk)

**Live URLs**: https://hyperscope-frontend-797247445957.us-east5.run.app · https://hyperscope-backend-797247445957.us-east5.run.app

**Final numbers:**
- **1,027 facilities** (Baxtel 689 + PEC + Loudoun ArcGIS + curated)
- **20 counties** fully scored (ordinances + proactiveness + tax revenue + key supervisors + deep_research)
- **31 of 33 ordinances** have DIRECT links to actual section text (Loudoun §5.05→datacenterstandards, PWC DCOZO→municode anchor, Fairfax Article 4→encodeplus, Henrico→legistar, Stafford→municode)
- **258 docs in Vertex RAG corpus**: 136 LOUDOUN_ + 84 NEWS_ + 24 VA_POLICY_ + 13 PWC_ + 1 JLARC
- **741 verbatim citizen concerns** linked to specific facilities (PW Digital Gateway 559, Loudoun cluster 142, Fairfax 200+)
- **742 news articles** ingested (Google News RSS + citation matcher), 84 indexed in RAG w/ source filters
- **21 verified operator commitments** (5 demo facilities)
- **33 Gemini 2.5 Pro grounded "Why Virginia" facts** across 7 themes, 33/33 URL-verified
- **220 of 230 URLs** HTTP-200 verified; 10 anti-bot 403s browser-verified via WebFetch

**Day 3 shipped:**
1. **6 parallel Gemini agents**:
   - Deep research (33 facts × 7 themes for /why-virginia/Deep Dive section)
   - Direct ordinance link resolver (31/33 landing pages → actual section URLs)
   - News → RAG ingest (84 articles indexed)
   - VA policy → RAG ingest (24 PDFs: JLARC, SCC, PJM, Sierra Club, synthetic compendiums)
   - Citation matcher (145 news URLs → facility records)
   - Transcript re-attribution (21 meetings moved to correct facilities)
2. **Pages added** — `/why-virginia` + `/citizen-toolkit` (nav links alongside Counties/Operators/Methodology). WhyVirginia content has Deep Dive section fetching from `/state/virginia/why`.
3. **Honest methodology rewrite** — `/methodology` page now leads w/ coverage caveats ("11 of 1,027 facilities fully scored"). 4-axis GNI: Concerns / Proactiveness / Best-Practices / Transparency. Mitigations axis dropped per data-honesty.
4. **Backend routes added** — `/state/virginia/why` (33-fact brief), `/state/virginia/energy` (7 ratepayer items), `/county/{slug}/sentiment` (RAG-grounded sentiment), `/county/{slug}/news`, `/facility/{id}/news`, `/pipeline/source/{name}` (raw .pipe JSON).
5. **AskAtlas chat upgrade** — Gemini 2.5 Pro w/ Vertex RAG, county_filter for LOUDOUN_ + PWC_, prefix filter for NEWS_ + VA_POLICY_. Per-fact "Ask Atlas" button on Deep Dive section fires `hyperscope-open-chat` CustomEvent → chat opens w/ prefilled query.
6. **Map enhancements** — VA county polygon overlay (134 counties, 2-color by has-data-center status, tracks year slider). Submarine cable overlay toggle (MAREA / BRUSA / Dunant / Confluence-1 polylines + InfoWindow). Suitability popover removed per user request.
7. **Mitigations tab REMOVED** from FacilityPanel + N7 explained-removed in PipelineGraph.
8. **Layout fixes** — NewsTicker bar removed. ConcernCloud + Layer legend moved to left column. WhyVirginia + CitizenToolkit converted to dedicated pages.
9. **RocketRide branding** — Nav pill "RocketRide × Antigravity". PipelineGraph header "RocketRide Pipeline" + `.pipe source` link to `/pipeline/source/facility` raw JSON. `ROCKETRIDE.md` at repo root.
10. **Pitch deck** — `coaching/Hyperscope-Pitch.pptx` (8 slides, 3-min flow + 1-min Q&A, visual QA passed). Slides: title, problem, solution, demo flow, AI-is-the-spine, cross-verified sources, citizen impact, try-it-live + rubric self-score.

**Cost session-total:** ~$15 of $25 GCP credit ($10 remaining).

### Day 2.5 final — SHIPPED (backend rev 00009-g87, frontend rev 00009-9jc)

**Live URLs:**
- Frontend: https://hyperscope-frontend-797247445957.us-east5.run.app
- Backend: https://hyperscope-backend-797247445957.us-east5.run.app

**Headline numbers:**
- **934 facilities** in atlas (was 102 at Day 2 start). Loudoun: 537 facilities post-PEC merge (+80 PROPOSED in-pipeline records uniquely from PEC). PWC: 19. Sources: BAXTEL 687, LOUDOUN ArcGIS 56, PEC ArcGIS 13, PEC Loudoun ArcGIS 93, base 96. Some rows multi-tagged.
- **20 counties** with full ordinance + state policy + proactiveness scoring (was 10). 10-axis rubric (Sierra Club / VACo / JLARC anchored, weights = 100).
- **741 verbatim concerns** linked to specific facilities. Top buckets: PW Digital Gateway 559, Loudoun-cluster 142, Fairfax 200+, Stafford 112.
- **742 news articles** ingested across 30 facilities + 20 counties via Google News RSS + citation-matched from Gemini deep_research URLs. UNIQUE(url) deduped.
- **147 Vertex RAG docs** indexed: 134 LOUDOUN_-prefixed PDFs (Belmont Cove, NOVEC substation, Tuscarora Landbay, West Belmont, etc.) + 13 PWC_-prefixed (PW Digital Gateway CPA staff report, BOS resolution, proffer packets, FOX5 + PEC transcripts) + JLARC 2024 PDF. All filter-by-prefix.
- **All citations cross-verified.** 200 of 205 URL-probed assets return 200 via Chrome User-Agent; remaining 10 are anti-bot 403s (ecode360, vedp, battlefields, wikipedia, fauquier) confirmed live via WebFetch and noted in `county_data.json._verification`. 156 Vertex grounding-redirect URLs resolved to canonical destinations (150 of 156 in first pass; 5 retried, 1 dropped).

**Shipped in this push:**

1. **Pipeline UX clarity** — explainer header + "✓ Tabs refreshed N sec ago" pill + "Re-run live (hits Gemini)" button (`?live=1` bypass). PipelineGraph: orange "RocketRide Pipeline" label + ".pipe source" link to `/pipeline/source/facility` raw JSON.

2. **ArcGIS atlas enrichment** — PEC NoVa (265) + Loudoun BOS (72) + PEC Loudoun (201; 93 net-new inserts including 80 PROPOSED). PWC `gisweb.pwcva.gov` returned 500s on REST query; data fetched from PEC + Loudoun feeds instead. Migration `002_arcgis.sql` adds permit_status, planned_gfa, GPIN parcel, etc.

3. **Real operator commitments** — 21 verified commitments seeded for the 5 demo facilities (PW Digital Gateway, STACK Stafford, AWS Ashburn AVA8, MSFT Boydton, Meta Henrico). Each has source_url + verifiability tier. `mitigations` table previously empty.

4. **County ordinance structured field** — 20 counties hand-curated (10) + agent-discovered (10 new: Frederick, Greene, Goochland, Hanover, Powhatan, Charles City, King George, Culpeper, Orange, Madison) via Gemini Pro + Google Search. Each w/ in-force + in-progress + key_event + link.

5. **Proactiveness rubric** — `proactiveness_rubric.json` 10 axes (Discretionary Review 15, Noise 12, Setbacks 12, Water 11, Generator Emissions 10, Transparency 11, Energy Efficiency 9, Ratepayer 9, Cumulative Impact 6, Decommissioning 5). All 20 counties scored. Top scorers: Fauquier 44/D, PWC 42/D, Loudoun 35/F — Virginia counties have procedural reforms but performance-standard codification gaps.

6. **VA energy + ratepayer research** — new `/state/virginia/energy` route + 7 ratepayer-protection items + `energy_ratepayer.json`. JLARC ($14-$37/mo residential bill rise by 2040), PJM 2025/26 auction ($444.26/MW-day DOM zone), SCC GS-5 rate class (PUR-2025-00058 effective 2027-01-01), 2026 SB 253 / HB 1393 (residential -$5.50/mo, DC +15.8%), AG Consumer Counsel.

7. **State policy block** — `state_policy.json` w/ JLARC, SCC GS-5 (corrected from stale PUR-2024-00046 to operative PUR-2025-00058), GA bills, Dominion 2024 IRP, DEQ Title V. Shovels.ai × Baxtel × VEDP cross-check on headline stats. WhyVirginia component w/ 12 facts.

8. **Submarine cables** — TeleGeography GeoJSON 4 VA cables (MAREA, BRUSA, Dunant, Confluence-1) saved to `frontend/public/va-cables.geojson`. Map toggle renders polylines + InfoWindow w/ owners/capacity/RFS.

9. **VA county polygons** — 134 VA counties+cities from US Census Bureau (cartographic 500k) saved to `frontend/public/va-counties.geojson`. 2-color rendering: orange (has data centers at current year, tracks slider) vs faint gray (none). Click → /county/{slug} or filter map. Suitability popover removed per user request.

10. **News ingest** — `news_articles` table (migration 003) w/ 742 rows. Google News RSS per facility + per county. Citation matcher pulled Gemini deep_research URLs + matched to facilities. News tab on FacilityPanel + News section on county detail page.

11. **AskAtlas RAG-grounded chat** — Gemini 2.5 Pro w/ Vertex RAG, county_filter LOUDOUN_/PWC_. 6 sample queries return 5-8 citations each. Frontend shows clickable citation cards w/ provenance badges (kind=rag, kind=primary).

12. **CitizenToolkit + WhyVirginia in header** — 4 cards (best practices, opportunity costs, ordinance verification, ask grounded questions). New tagline: "Citizen empowerment for the AI build-out — see the facts, weigh the trade-offs, verify the ordinances." RocketRide × Antigravity branding pill in nav.

13. **RocketRide visibility** — `ROCKETRIDE.md` at repo root documents 3 .pipe files + architecture + Antigravity authoring. `/pipeline/source/{name}` backend route serves raw .pipe content. Header badge in nav. PipelineGraph ".pipe source" link.

**Cost spent this session:** ~$10 of GCP credit (5 agents @ ~$0.50-3 each + ~6 Cloud Build runs + ~50 Gemini Pro RAG calls).

**Known gaps:**
- Facility 82 News tab empty (news matched to facility 81 PW Digital Gateway North; only one of two PW Digital Gateway facilities). Click facility 81 for full news.
- 25 transcripts still on TAC catch-all (id=618) — they cover non-NoVa jurisdictions (WV, MD, GA) so they correctly stay there.
- PWC `gisweb.pwcva.gov` Build_Out_Analysis layer returns 500 — server-side, not fixable from our side.

### Day 2.5 polish pass — IN PROGRESS (backend rev 00004 live, frontend pending)

User feedback after seeing the live demo + flood of new resources. North star: **citizen empowerment — every change must answer one of 6 questions** (what does this data center give my county? what did the operator commit to? what are neighbors saying? best practices? what rules govern? who are the players?).

Shipped + live on backend rev 00004:
- **Pipeline tab UX clarified.** Header explainer + "✓ Tabs refreshed N sec ago" pill + `Re-run live (hits Gemini)` button via `?live=1`. Files: `frontend/components/PipelineGraph.tsx`, `frontend/components/FacilityPanel.tsx`, `frontend/lib/api.ts` (triggerPipeline now accepts options.live).
- **ArcGIS atlas enrichment.** Pulled PEC NoVa (265 records) + Loudoun (72 records) ArcGIS REST endpoints. Dedupe by address + 300m haversine. 102 → 165 facilities (+63 inventory-only markers). PWC server returns 500 on REST query — not our bug. Files: `backend/services/arcgis_enrich.py`, `backend/migrations/002_arcgis.sql`.
- **Real operator commitments seeded.** `mitigations` table was 0 rows; now 21 verified commitments across 5 demo facilities (PW Digital Gateway, STACK Stafford, AWS Ashburn, MSFT Boydton, Meta Henrico). Each has source_url + verifiability tier. Files: `backend/services/seed_commitments.py`, `backend/services/cache.py` (added `upsert_mitigation`).
- **County ordinance structured data.** Hand-curated 10 counties w/ existing + in-progress ordinances + key event + link. Visible on `/counties` cards as badges, on `/county/{slug}` as OrdinanceCard, on facility Regulatory tab as compact card. Files: `backend/services/seed_ordinances.py`, `frontend/components/OrdinanceCard.tsx`.
- **State policy block.** New `/state/virginia` route serving `state_policy.json` w/ JLARC, SCC large-user rate class, GA bills, Dominion IRP, DEQ thresholds + Shovels.ai headline stats (1,239 VA permits = 80.4% of US). Top of `/counties` page now renders `StatePolicyBlock`. Files: `backend/data/state_policy.json`, `frontend/components/StatePolicyBlock.tsx`.
- **Benefits + provenance.** New BenefitsBlock on Overview tab w/ two columns: Estimated (industry-comp: tax-share %, capex, jobs, water) + Committed (from real mitigations table w/ source URLs). ProvenanceBadge pills on Concerns (primary if YouTube), Best Practices (RAG cited), Mitigations (primary/ai), Overview brief (ai). Files: `frontend/lib/costBenefit.ts`, `frontend/components/BenefitsBlock.tsx`, `frontend/components/ProvenanceBadge.tsx`, FacilityPanel.
- **Map dual-layer.** Inventory-only markers (small white dots, tooltip-only) vs analyzed (operator-tinted, click-to-panel). Toggle in legend. File: `frontend/components/Map.tsx`.

In-flight (parallel background agents — see "Open at session-restart"):
- **Baxtel scraper agent.** Atlas already grew 165 → 512 (+347 BAXTEL facilities). Agent still finalizing.
- **County ordinance discovery agent.** Expanded country list from 10 → 20 (added Frederick, Greene, Goochland, Hanover, Powhatan, Charles City, King George, Culpeper, Orange, Madison). Currently 6/20 cached + 1 fully scored w/ proactiveness. Agent still scoring.
- **Proactiveness rubric agent.** Built 10-axis rubric (`backend/data/proactiveness_rubric.json`, 30KB) from Sierra Club VA + JLARC + VACo + Univ Richmond. Built `proactiveness_scorer.py` module. Sample scoring TBD.

Deferred resources to feed into next iteration:
- VEDP (https://www.vedp.org/industry/data-centers) — state economic dev perspective on data center incentives
- Univ Richmond guides (https://libguides.richmond.edu/datacenters/virginiadatacenters + /solutions)
- ArcGIS layer 491cad2d300f4c659365e39842680a2f
- Sierra Club Unconstrained Demand PDF (https://img.vasierra.club/UnconstrainedDemand_SinglePage.pdf)

### Frontend env baking — FIXED (rev 00005)

Frontend was deployed since session 1 but browser threw "This page couldn't load" because `NEXT_PUBLIC_BACKEND_URL` baked as `http://localhost:8000` (Next.js inlines `NEXT_PUBLIC_*` at build time, build had no value set). Root causes:
1. Frontend `.gitignore` matches `.env*` so `.env.production` got stripped from Cloud Build context (gcloud falls back to .gitignore w/o a .gcloudignore)
2. Even with .gcloudignore allowing the file, Next.js `.env.production` auto-load didn't inline reliably inside Docker. Switched to explicit `--build-arg` via cloudbuild.yaml.

Fix:
- New file: `frontend/.gcloudignore` (overrides .gitignore for build upload)
- New file: `frontend/.env.production` (kept for local `npm run build` parity; both keys hardcoded)
- Existing `frontend/cloudbuild.yaml` already had `--build-arg` plumbing — just needed correct substitutions:
  ```
  gcloud builds submit --config cloudbuild.yaml \
    --substitutions=_MAPS_KEY=<key>,_BACKEND_URL=https://hyperscope-backend-797247445957.us-east5.run.app .
  ```
- Verified: `grep -E "hyperscope-backend|localhost" frontend bundle chunks` → only backend URL, no localhost.
- Frontend `https://hyperscope-frontend-797247445957.us-east5.run.app` now loads + fetches /atlas successfully. Maps tiles still need API key referrer update for `*.run.app`.

### Pipeline pre-cache + SSE replay — LIVE (backend rev 00003)

Demo clicks on the 5 pre-cached facilities now stream a realistic 18-event SSE tape in ~10s instead of stalling on Gemini calls. No live LLM calls during the demo flow.

- New files: `backend/services/pre_cache_pipeline.py`
- Modified: `backend/services/cache.py` (added `save_pipeline_events` / `load_pipeline_events`), `backend/pipelines/runner.py` (cache-check + `_replay_event_tape` at top of `run_pipeline_async`), `backend/main.py` (`live=1` query param to bypass cache)
- Cache storage: `pipeline_runs` table (was unused before), keyed by `(pipeline_type, target_id)` w/ `events_json` TEXT column. Tapes rebuilt by re-running CLI; old ones evicted automatically.
- Pre-cached facility IDs: **82 (PW Digital Gateway South, hero contested F=5), 120 (STACK Stafford, top B=75), 32 (AWS Ashburn AVA8, B=70), 115 (Microsoft Boydton Expansion, B=65), 108 (Meta Henrico DC2, B=64)**
- Verified live: `POST /pipeline/run/facility {"facility_id": 82}` → `{"cached": true}` → SSE streams N1–N10 with PW-specific real quotes (Chap Peterson, David Duncan, American Battlefield Trust) + real YouTube URLs
- Pacing constants in `runner.py`: `REPLAY_INTER_EVENT_SEC=0.28`, `REPLAY_STAGE_GAP_SEC=0.55`
- To force a fresh live run (bypass cache): `POST /pipeline/run/facility?live=1`
- To rebuild tapes after data changes: `cd backend && .venv/Scripts/python -m services.pre_cache_pipeline --force`

### Cloud Run — both services LIVE (rev 00003 backend, 00002 frontend)

- **Frontend**: https://hyperscope-frontend-797247445957.us-east5.run.app
- **Backend**: https://hyperscope-backend-797247445957.us-east5.run.app
- Region: us-east5 (chosen because us-central1 has Vertex RAG Spanner-mode allowlist restriction)
- Both gen2 runtime, --allow-unauthenticated
- Service account: hyperscope-cloudrun@YOUR_GCP_PROJECT_ID.iam.gserviceaccount.com (Vertex AI User role)
- Image: us-east5-docker.pkg.dev/rocketrite-hackathon/hyperscope/{backend,frontend}:latest

### Deep Research on 10 counties — DONE

Gemini 2.5 Pro + google_search grounding ran via `services/county_deep_research.py`.
Results saved to `backend/data/county_data.json` under `deep_research` key per county.
- 10/10 counties
- 156 total web citations (hklaw.com, mcguirewoods.com, virginiabusiness.com, blueridgeleader.com, etc.)
- Sample finding: "March 18, 2025, the Board of Supervisors enacted a major policy shift by voting 7-2 to eliminate by-right development for data centers" (Loudoun)
- Frontend renders new orange-bordered "Deep Research" section on `/county/[slug]` w/ 4 headings + collapsible citation list
- Cost: ~$2 on Vertex Pro

### Spend so far on $25 GCP credit

| Item | Cost |
|---|---:|
| Vertex Pro Best-Practices Auditor × 11 facilities | ~$0.55 |
| Vertex Pro Deep Research × 10 counties | ~$2.00 |
| Cloud Run + Build + Artifact Registry | ~$0.01 |
| **Total** | **~$2.56** |
| **Runway** | **~$22.44** |

### Pending user action — Maps key referrer

Map tiles render blank on the Cloud Run URL until the Google Maps API key referrer allowlist includes `*.run.app`. User has not updated it yet.

Fix (~30 sec):
1. https://console.cloud.google.com/google/maps-apis/credentials?project=YOUR_GCP_PROJECT_ID
2. Click Maps key (`AIza...`)
3. Website restrictions → Add → your Cloud Run frontend URL AND `https://*.run.app/*`
4. Save

### Planning commission PDF scraper — STARTED, NOT COMPLETE

- Probed Loudoun Granicus archive successfully (https://loudoun.granicus.com/ViewPublisher.php?view_id=68)
- AgendaViewer URLs identified (clip_id pattern)
- Did not finish: parse agenda pages → find PDF download links → keyword-filter for "data center" → run Gemini Flash on top 5-10 PDFs per county
- Build path next session: `services/granicus_scraper.py` similar to `youtube_pipeline.py`

### Other deferred items (not started)

- JLARC citation page numbers still show `None` (Vertex RAG SDK quirk; non-blocking)
- Custom domain pointing at Cloud Run URLs
- Vertex RAG corpus has only JLARC (1 PDF). Could add: Loudoun overlay, PWC DCOZO, Fairfax 2024 amendment, EPA, DOE, Uptime, SCC orders (~10 more PDFs)

## ⚠️ Original handoff content below — much is still valid but supplemented by the ⚡ section above

## State summary — everything below is LIVE + COMMITTED

| Layer | Count | Source | Cost so far |
|---|---:|---|---:|
| Atlas facilities | 102 | Curated VA data centers (Loudoun 55, PWC 16, Fairfax 10, ...) | $0 |
| Operators | 20 | AWS, MSFT, Google, Meta, Equinix, DR, QTS, etc. | $0 |
| Counties | 10 | Loudoun, PWC, Fairfax, Henrico, Mecklenburg, Spotsy, Fauquier, Caroline, Stafford, Albemarle | $0 |
| Real meeting transcripts | 13 (~400KB) | YouTube via NotebookLM ingest one-time | $0 |
| Real community concerns | 156 | Gemini 2.5 Flash (free tier) → cached SQLite | $0 |
| Claude Opus facility briefs | 11 | Authored in-session | $0 |
| Claude Opus operator wikis | 11 | Authored in-session | $0 |
| Claude Opus county wikis | 10 | Authored in-session | $0 |
| Vertex RAG Corpus | 1 (JLARC 2024 Data Center Report, 9.9 MB) | Vertex AI in us-east5 | ~$0 |
| Best-Practices Auditor runs | 11 / 11 facilities scored | Vertex AI Gemini 2.5 Pro + RAG grounding | ~$0.55 |
| **Total of $25 GCP credit spent** | | | **~$0.55** |

## Critical IDs + paths

- GCP project: `rocketrite-hackathon`
- gcloud account: `kevinsosborne@gmail.com` (NOT cenergypower)
- GCP region: `us-east5` (us-central1 has Spanner allowlist restriction)
- Vertex RAG corpus: `projects/rocketrite-hackathon/locations/us-east5/ragCorpora/2305843009213693952`
- Working dir: `C:\Users\kosbo\OneDrive\Documents\Claude\Google Hackathon\hyperscope`
- Backend port: 8000
- Frontend port: 3000

## Active services / background tasks (check before resuming)

```powershell
# Backend (FastAPI on :8000) — task ID bvdh691vi
# Frontend (Next.js on :3000) — task ID bh7vlbawk (or restart)
# Background daemon — task ID bg47x0bk8 (may have died)

# Restart all 3 in 3 commands:
cd "C:\Users\kosbo\OneDrive\Documents\Claude\Google Hackathon\hyperscope\backend"
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --log-level warning &

cd "C:\Users\kosbo\OneDrive\Documents\Claude\Google Hackathon\hyperscope\frontend"
npm run dev &

# Daemon (optional — only if expanding facility coverage)
cd ..\backend
.\.venv\Scripts\python.exe -m services.background_fetcher --rate=12 --no-discovery &
```

## Env state (`backend/.env`)

```
YOUTUBE_DATA_API_KEY=YOUR_YOUTUBE_DATA_API_KEY
GEMINI_API_KEY=YOUR_GEMINI_API_KEY  # free tier, used as fallback
GCP_PROJECT_ID=YOUR_GCP_PROJECT_ID
GCP_REGION=us-east5
VERTEX_RAG_CORPUS=projects/YOUR_GCP_PROJECT_ID/locations/us-east5/ragCorpora/YOUR_CORPUS_ID
GEMINI_FLASH_MODEL=gemini-2.5-flash
GEMINI_FLASH_LITE_MODEL=gemini-2.5-flash-lite
GEMINI_PRO_MODEL=gemini-2.5-pro
SYNTHESIZER_MODEL=gemini-2.5-flash
RANKER_MODEL=gemini-2.5-flash
SQLITE_PATH=./data/atlas.sqlite
DEMO_MODE=true
```

Frontend env (`frontend/.env.local`):
```
NEXT_PUBLIC_GOOGLE_MAPS_KEY=YOUR_GOOGLE_MAPS_API_KEY
NEXT_PUBLIC_BACKEND_URL=http://localhost:8000
```

## Demo routes (verified live before handoff)

- `/` — map + TimeSlider + ConcernCloud + NewsTicker + FacilityPanel + SuitabilityPopover + AskAtlas chat
- `/counties` — 10 county cards
- `/county/loudoun` — county wiki + tax breakdown + facility table
- `/operators` — Good Neighbor Index leaderboard
- `/operator/aws` — operator wiki + portfolio radar
- `/methodology` — draggable weight sliders
- API: `/atlas`, `/atlas/operators`, `/atlas/counties`, `/county/{slug}`, `/operator/{slug}`, `/facility/{id}`, `/pipeline/run/{type}`, `/pipeline/stream/{job}`, `/atlas/query`, `/admin/quota`

## Repo state

Branch: `master`. Last commit:
```
bbd30ec Vertex AI RAG live: 11 facilities scored w/ JLARC-grounded citations
```

Clean working tree. ~40+ commits. Vendor cloned (gitignored): rocketride-server, rocketride-workshops, awesome-rocketride, adk-samples.

## Next session priorities (Day 2)

### Priority 1 — DEPLOY (~45 min)

Follow `coaching/deploy.md`:
1. **Backend → Cloud Run** (us-east5 region to match RAG corpus):
   ```powershell
   cd backend
   gcloud auth configure-docker us-east5-docker.pkg.dev
   gcloud builds submit --tag us-east5-docker.pkg.dev/rocketrite-hackathon/hyperscope/backend:latest .
   gcloud run deploy hyperscope-backend `
     --image us-east5-docker.pkg.dev/rocketrite-hackathon/hyperscope/backend:latest `
     --region us-east5 --execution-environment gen2 --allow-unauthenticated `
     --service-account="<sa-email>" `
     --set-env-vars "GCP_PROJECT_ID=YOUR_GCP_PROJECT_ID,GCP_REGION=us-east5,VERTEX_RAG_CORPUS=projects/YOUR_GCP_PROJECT_ID/locations/us-east5/ragCorpora/YOUR_CORPUS_ID,GEMINI_API_KEY=YOUR_GEMINI_API_KEY,YOUTUBE_DATA_API_KEY=YOUR_YOUTUBE_DATA_API_KEY"
   ```
   Note Cloud Run service URL.

2. **Service account** (if not auto-created): IAM → SA → Create `hyperscope-cloudrun` → grant Vertex AI User + Storage Object Viewer.

3. **Frontend → Vercel**:
   ```powershell
   cd frontend
   npm install -g vercel
   vercel login
   vercel env add NEXT_PUBLIC_GOOGLE_MAPS_KEY production  # paste Maps key
   vercel env add NEXT_PUBLIC_BACKEND_URL production       # paste Cloud Run URL
   vercel --prod
   ```

4. **Update Google Maps key restriction** to include `https://*.vercel.app/*`.

5. **E2E smoke-test on phone**: open Vercel URL → click facility → see Best Practices tab w/ JLARC citations.

### Priority 2 — DEMO POLISH (~30 min)

- Pre-cache pipeline runs SSE for 2-3 demo facilities so PipelineGraph component shows real progress, not stubs
- Add HIFLD substations overlay (deferred; download from https://hifld-geoplatform.opendata.arcgis.com w/ correct URL — last attempt 400'd)
- Citation page numbers in JLARC are showing `None` (Vertex RAG SDK quirk). Either parse from chunk_preview text OR check newer SDK version
- Pitch rehearsal — use `coaching/pitch.md`

### Priority 3 — STRETCH (only if time)

- Upload more RAG corpus docs (Loudoun overlay, PWC DCOZO) — these need correct URLs from county sites
- Deep Research API on top 5 facilities (cost: ~$5)
- SCC docket scraper to enrich Regulatory tab w/ real filings

## Pitch summary (read `coaching/pitch.md` for full)

Frame: **civic engagement platform** (not opposition aggregator)
- **Concerns** — 156 real verbatim quotes from named public-meeting speakers
- **Benefits** — tax revenue per county, $ to general fund, ratepayer effects
- **Best practices** — JLARC 2024 Pro-RAG-grounded scoring per facility
- **Common ground** — county wikis identify hearings, advocacy orgs, civic-engagement entry points

3-min demo flow:
1. Time-slider Play → 26 years of VA DC growth in 10s
2. Click contested facility (🔥 badge) → real BOS quotes
3. Click Best Practices tab → JLARC RAG citations w/ chunk previews
4. Methodology page → drag weight sliders → leaderboard re-ranks live
5. AskAtlas chat → "Tell me about AWS" → Claude wiki w/ inline links
6. /county/loudoun → tax-revenue % chart + key supervisors

## Costs + quotas

| Service | Today's spend | Budget |
|---|---:|---:|
| GCP credit ($25 TryGCP) | ~$0.55 | $25 |
| AI Studio prepay (free tier) | $0 | depleted |
| YouTube Data API | 1,180 / 9,000 units | 10k/day cap |
| Vercel Hobby | $0 | unlimited |
| Cloud Run (when deployed) | ~$0 | 2M req/mo free |

Total burn for full demo run on Day 2: estimated $1-3 more. Leaves $22+ runway.

## Open issues / known limits

1. **Page numbers in citations show `None`** — Vertex RAG SDK quirk. Citations still link to JLARC doc name. Fixable by parsing page from chunk_preview text or upgrading SDK.
2. **Background daemon hit YouTube IP-rate-limit** — backed off w/ 10-min cooldown loop. May or may not have drained more videos overnight. Check `discovered_videos` table count vs `meetings` table count to see progress.
3. **AI Studio File Search wiring is in code but unused** — Vertex RAG path won. File Search code still works if you ever switch back; kept as fallback.
4. **Auth has "no quota project" warning** — non-fatal. Production deploy will use proper service account.
5. **uvicorn doesn't auto-reload on this Windows + OneDrive path** — restart manually after backend edits.

## Files to read at session start

1. `README.md` — current state overview
2. `coaching/pitch.md` — demo script
3. `coaching/deploy.md` — Vercel + Cloud Run steps
4. `coaching/judging-fit.md` — how Hyperscope maps to the 4 judging criteria
5. `i-am-at-a-lazy-jellyfish.md` (in `~/.claude/plans/`) — original plan (mostly superseded by this handoff)

## Last verified working

- Backend: `curl http://127.0.0.1:8000/healthz` → `{"ok":true}` ✅
- Frontend: `curl http://127.0.0.1:3000` → HTTP 200 ✅
- Vertex RAG: 11/11 facilities scored, 55 citations ✅
- AskAtlas chat: tested 4 queries, all returned wiki-grounded answers ✅
- Operator + county + facility pages: all routes return HTTP 200 ✅
- Production build: `npm run build` → 0 TS errors, 7 routes ✅

🤖 Built w/ Claude Opus 4.7 + Gemini 2.5 Pro/Flash + Google Antigravity + RocketRide.
