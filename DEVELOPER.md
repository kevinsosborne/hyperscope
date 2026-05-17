# Hyperscope

**Virginia Data Center Transparency Atlas.** Public-record civic-tech tool. Maps every known data center in Virginia, synthesizes community concerns from real Board of Supervisors meetings + local news, tracks operator commitments, ranks operators on a transparent Good Neighbor Index, and answers natural-language questions via a Claude-authored wiki layer.

Built for **GDG Newport Beach × RocketRide Hackathon — May 16–17, 2026.**

## Live state

| Layer | Count | Origin |
|---|---:|---|
| Facilities | 102 | Operator websites, FERC, DataCenterMap, news |
| Counties | 10 | Loudoun 55 / PWC 16 / Fairfax 10 / Henrico 7 / Mecklenburg 4 / Spotsylvania 3 / Caroline 2 / Fauquier 2 / Stafford 2 / Albemarle 1 |
| Operators | 20 | AWS, Microsoft, Google, Meta, Equinix, Digital Realty, QTS, CyrusOne, Aligned, Compass, Vantage, STACK, DataBank, Iron Mountain, NTT, EdgeConneX, Sabey, CloudHQ, Coresite, Other |
| Total MW | 9,422 | Matches real industry size |
| Real meeting transcripts | 13 (~400KB) | YouTube w/ verified IDs |
| **Real community concerns** | **156** | Gemini 2.5 Flash extracting verbatim quotes from real transcripts |
| Facility briefs | 11 | Claude Opus 4.7 synthesis, ~18KB |
| Operator wikis | 11 | Claude Opus 4.7, ~20KB |
| VA SCC dockets per operator | 4–6 | Real PUR docket numbers |
| YouTube discovery queue | 76 pending | Free-tier locked at 9k units/day |

## Architecture

```
Vercel (Next.js 16)
  ├─ /                  -- map + TimeSlider + ConcernCloud + NewsTicker + FacilityPanel + AskAtlas chat
  ├─ /operators         -- sortable Good Neighbor Index leaderboard + radar
  ├─ /operator/[slug]   -- operator wiki + facility table + portfolio radar
  └─ /methodology       -- draggable weight sliders → live re-rank

Cloud Run (FastAPI)
  ├─ GET  /atlas                 -- 102 facilities
  ├─ GET  /facility/{id}         -- detail + concerns + mitigations + regulatory + score + brief
  ├─ GET  /operator/{slug}       -- portfolio + wiki + facilities
  ├─ GET  /atlas/operators       -- weighted GNI leaderboard
  ├─ POST /pipeline/run/{type}   -- RocketRide pipeline trigger (facility/suitability/operator/chat)
  ├─ GET  /pipeline/stream/{job} -- SSE pipeline node-by-node execution
  ├─ POST /atlas/query           -- atlas chat tools (wiki_search, sql_query, concerns_search, ...)
  └─ GET  /admin/quota           -- YouTube Data API daily usage
        ↓
SQLite atlas + Google Cloud (Vertex AI, GCS, Cloud Run)
```

## Multi-model AI stack

| Agent | Model | Why |
|---|---|---|
| Concern Extractor | Gemini 2.5 Flash (1M context) | Read 158k-char Belmont BOS hearing in one call |
| Concern Classifier | Gemini 2.5 Flash-Lite | $0.05/$0.20 per 1M tok — cheap bulk classification |
| Mitigation Tracker | Gemini 2.5 Flash | Bulk extraction |
| Best-Practices Auditor | Gemini 2.5 Pro + Vertex AI RAG | RAG-grounded policy reasoning (Loudoun overlay, PWC DCOZO, JLARC 2024, EPA, Uptime) |
| **Facility Synthesizer** | **Claude Opus 4.7** | Per-facility 3-paragraph executive brief, journalism voice |
| **Operator Ranker / Wiki** | **Claude Opus 4.7** | Cross-portfolio synthesis (4-5 paragraph wiki) |
| Atlas Chat | Gemini Pro (paid tier) OR keyword router (free tier) w/ 5 tools | wiki_search → concerns_search → sql_query → news_search → vertex_rag_query |

## Free-tier safe

| Service | Used today | Cap |
|---|---:|---:|
| YouTube Data API v3 | 1,180 units | 9,000/day (self-enforced; YouTube cap is 10,000) |
| Gemini 2.5 Flash | ~20 calls | Free tier: 20/day · Paid Tier 1: 1000+ RPM |
| Google Maps JS API | <100 loads | 28k/month free |
| Vercel | $0 | Hobby tier: unlimited |
| Cloud Run | $0 | First 2M req/mo free |
| Claude API | $0 (Max session) | N/A — used Opus 4.7 directly in dev session |

Total demo spend projection on $25 GCP credit: **~$1.50 per full pipeline run, ~16 runs possible.**

## Security

This public repo is **scrubbed of all API keys + GCP identifiers** before release. Every secret is referenced via env var. `.gitignore` blocks `.env`, `.env.*` (except `.env.example`), service-account JSON, `*.pem`, and any credential file pattern from ever being committed. See [`SECURITY-NOTES.md`](SECURITY-NOTES.md).

## Setup

### 1. Get your own keys

| Key | Where | Notes |
|---|---|---|
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey | Free tier OK for dev. |
| `YOUTUBE_DATA_API_KEY` | https://console.cloud.google.com/apis/credentials | Restrict to YouTube Data API v3. |
| `NEXT_PUBLIC_GOOGLE_MAPS_KEY` | https://console.cloud.google.com/google/maps-apis/credentials | Enable Maps JavaScript API + Geocoding. |
| GCP project + service account | https://console.cloud.google.com | Needed only for Vertex AI RAG (optional). Create a service account with `Vertex AI User` + `Storage Object Viewer` roles, download the JSON key. |

### 2. Configure env files

```bash
# Backend
cp backend/.env.example backend/.env
# edit backend/.env -> paste GEMINI_API_KEY, YOUTUBE_DATA_API_KEY, GCP_PROJECT_ID, etc.

# Frontend
cp frontend/.env.local.example frontend/.env.local
# edit frontend/.env.local -> paste NEXT_PUBLIC_GOOGLE_MAPS_KEY
```

### 3. Run locally

```bash
# Backend
cd backend
python -m venv .venv
.venv/Scripts/activate          # PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m services.atlas_seed         # 102 facilities into SQLite
python -m services.seed_scores        # heuristic scorecards
python -m services.seed_transcripts   # 13 cached transcripts
python -m services.pre_cache_concerns # Gemini Flash → 156 real concerns
uvicorn main:app --reload --port 8000

# Frontend (new shell)
cd frontend
npm install
npm run dev
```

Open http://localhost:3000

### 4. Required env vars

- `NEXT_PUBLIC_GOOGLE_MAPS_KEY` — Maps JS API key
- `NEXT_PUBLIC_BACKEND_URL` — backend service URL (default `http://localhost:8000`)
- `GEMINI_API_KEY` — AI Studio key
- `YOUTUBE_DATA_API_KEY` — Cloud Console, restricted to YouTube Data API v3

### 5. Optional env vars

- `ANTHROPIC_API_KEY` — flip synthesizer/ranker to Claude
- `GOOGLE_APPLICATION_CREDENTIALS` — service-account JSON for Vertex RAG
- `GCP_PROJECT_ID`, `GCP_REGION`, `VERTEX_RAG_CORPUS` — Vertex AI RAG Engine path

## Demo flow (3 min)

See [`coaching/pitch.md`](coaching/pitch.md) for the full script + judge Q&A prep.

Highlights:
- Hit Play on time slider → 26 years of Virginia data-center growth in 10 seconds
- Click any 🔥 marker → real BOS quotes w/ YouTube timestamp deep-links
- Click empty land → suitability pipeline runs live
- Drag Methodology weight sliders → leaderboard re-ranks live
- AskAtlas chat: "Tell me about AWS" → Claude-authored wiki

## Built ON

| Required by hackathon | Used here |
|---|---|
| Google product | Gemini 2.5 Flash + Flash-Lite + 2.5 Pro · Vertex AI RAG · Google Maps JS API · YouTube Data API v3 · Google Antigravity IDE · Cloud Run |
| RocketRide | Native `.pipe` JSON pipeline files (`backend/pipelines/*.pipe`) openable in Antigravity for visual graph + production runtime via FastAPI orchestrator |

## Repo

```
hyperscope/
├── frontend/                       # Next.js 16
│   ├── app/                        # /, /operators, /operator/[slug], /methodology
│   ├── components/                 # Map, TimeSlider, FacilityPanel, PipelineGraph,
│   │                               # ConcernCloud, NewsTicker, SuitabilityPopover, AskAtlasChat
│   └── lib/                        # api.ts (typed client), store.ts (zustand), utils.ts
├── backend/                        # FastAPI + RocketRide
│   ├── main.py                     # API endpoints
│   ├── migrations/001_initial.sql  # SQLite schema
│   ├── services/                   # cache, scoring, atlas_seed, transcript ingest,
│   │                               # pre_cache_concerns/briefs, va_scc_linker,
│   │                               # youtube_discovery, youtube_pipeline,
│   │                               # background_fetcher
│   ├── pipelines/                  # 3 RocketRide .pipe files + Python runner + nodes
│   │                               # + atlas_chat_tools (wiki_search, sql_query, etc)
│   ├── data/                       # SQLite atlas + cached transcripts + Claude-authored
│   │                               # facility briefs + operator wikis
│   └── Dockerfile                  # Cloud Run gen2 runtime
├── coaching/                       # Pitch deck, deploy guide, ADK patterns, JLARC sources
└── vendor/                         # rocketride-server + adk-samples (gitignored)
```

## Open source

MIT. Public-record civic-tech.

🤖 Built with Claude Opus 4.7 + Gemini 2.5 Flash + Google Antigravity + RocketRide.
