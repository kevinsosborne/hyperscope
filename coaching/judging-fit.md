# Hyperscope vs hackathon judging criteria

## (1) Impact — real problem, real-world use case, tangible value

**Problem**: Virginia hosts 70%+ of US data center capacity (~600 facilities, ~25 GW). Active live community fights — PW Digital Gateway, Loudoun substation backlash, Fauquier opposition, Mecklenburg expansion. No public tool exists that aggregates community concerns, operator commitments, and best-practice scoring across the industry.

**Real users with tangible value**:
| User | What they get |
|---|---|
| Local journalists (Loudoun Times, InsideNoVa, FFXNow, PWPerspective) | Searchable per-facility brief w/ YouTube-timestamped citations |
| County planning staff | Comparable scoring + best-practice references for new applications |
| Citizen advocacy groups | Track operator track record across counties |
| Real-estate brokers | Operator behavior history when siting nearby |
| Hyperscaler ESG / public-affairs teams | See how peers are perceived publicly |
| Financial / REIT analysts | Operator-level reputation metric |
| State legislators | Cross-county pattern data for policy |

**Specific value**: replaces 4-6 hours of manual research per facility w/ a 10-second click. Surfaces patterns no single county sees in isolation.

## (2) Innovation — creative / differentiated

What's never been done publicly:
1. **Good Neighbor Index** — first public ranking of data center operators on a 4-axis composite score from public records
2. **Live RocketRide pipeline visualization** — user clicks → 8 AI agents light up in real time, transparent execution rather than black box
3. **User-tunable methodology** — drag weight sliders, leaderboard re-ranks live (no other civic-tech tool exposes the rubric this way)
4. **Click empty land → suitability agent** — hypothetical "Could a 100 MW DC go here?" analysis grounded in real county zoning + transmission proximity + historical concern profile
5. **Self-updating Vertex AI RAG corpus** — pipeline writes new BOS transcripts + news articles back to the corpus; Vertex re-indexes automatically; app gets smarter over time WITHOUT redeploy
6. **Multi-model hybrid stack** — 5 models across 2 providers, each chosen for its strength, visible in the pipeline graph

## (3) Build quality — working prototype, solid flow, structured code

**Working prototype** (Day 1 noon):
- Backend live on `:8000` w/ 30 facilities seeded across 9 counties
- Frontend live on `:3000` w/ Mapbox map + TimeSlider + FacilityPanel + SSE PipelineGraph
- Full 10-node pipeline streams E2E in <2s stub-mode (real LLM mode ready when keys land)
- AWS US-East-1 (Ashburn) → 59/100 (C) sample scorecard

**Structure**:
```
hyperscope/
├── backend/
│   ├── main.py                # FastAPI w/ SSE
│   ├── migrations/001_initial.sql  # idempotent schema
│   ├── pipelines/             # RocketRide pipeline + 10 node implementations + agent prompts
│   │   ├── runner.py
│   │   ├── llm_clients.py     # unified Gemini/Claude/Vertex w/ stub-mode fallback
│   │   ├── prompts.py         # agent system prompts (versioned)
│   │   └── atlas_chat_tools.py # tool-use loop for chat agent
│   └── services/              # cache (SQLite), scoring (GNI), atlas_seed, SSE
├── frontend/
│   ├── app/                   # Next.js 16 App Router
│   ├── components/            # Map, TimeSlider, FacilityPanel, PipelineGraph (live SSE)
│   └── lib/                   # typed API client, Zustand store, utils
└── vendor/                    # cloned rocketride-server for pipeline-engine alignment
```

- Pydantic input/output models on all backend endpoints
- TypeScript types mirror backend types (Facility, Concern, Mitigation, PipelineEvent)
- Database migrations as SQL files (not ORM magic)
- Separate concerns: services know storage, pipelines know agents, components know UI
- SSE pipeline events typed end-to-end
- Stub-mode fallback so app demos w/o keys (graceful degradation)
- `.env.example` documented; secrets gitignored

## (4) AI use — meaningful AI

Not "an LLM call somewhere." Real heterogeneous AI architecture:

| Component | Why AI | Why this specific model |
|---|---|---|
| Concern Extractor (Gemini 2.5 Flash) | Reads 30-90 min BOS transcripts (~30k tokens each) and finds quotes that express community concern | 1M context = whole transcript in one shot, no chunking |
| Concern Classifier (Gemini 2.5 Flash-Lite) | Categorize each quote into 10 categories | $0.05/$0.20 per M tokens = cheap on volume |
| Mitigation Tracker (Gemini 2.5 Flash) | Extract operator + county commitments w/ source attribution | Bulk extraction, same context strength |
| Best-Practices Auditor (Gemini 3.1 Pro + Vertex AI RAG) | Score facility against Loudoun overlay + PWC DCOZO + Uptime publications | **RAG-grounded** — every claim cites the actual ordinance section |
| Facility Synthesizer (Claude Sonnet 4.6) | 3-paragraph executive brief per facility | Clean prose, neutral journalism voice |
| Operator Ranker (Claude Opus 4.7) | Cross-facility comparative judgment → operator GNI w/ tradeoff reasoning | Deepest reasoning task in the pipeline; weighted multi-axis tradeoffs |
| Atlas Chat (Gemini 3.1 Pro + tools) | Natural-language Q&A w/ SQL + concerns search + RAG retrieval tools | Tool-using agent loop, grounded answers |

**Meaningful AI demonstrations**:
- **Tool use** — Atlas Chat picks the right tool per question (SQL for comparative, RAG for standards, news for current events)
- **Grounded reasoning** — Best-Practices Auditor cites the specific Loudoun ordinance section that supports each score
- **Provider-hybrid** — Gemini for grounding + bulk, Claude for reasoning + prose. Right tool for the job, not religious model choice
- **Self-improving** — pipeline writes back to RAG corpus; Vertex re-indexes; future queries benefit from prior runs
- **Transparent execution** — SSE pipeline graph shows judges the AI working, not a black box

## Built ON top of Google + RocketRide

| Requirement | Met by |
|---|---|
| Google product | Antigravity IDE (dev), Gemini AI Studio (Flash/Flash-Lite/Pro), Vertex AI RAG Engine, Cloud Storage, Cloud Run, Mapbox (geo via Google Maps backend) |
| RocketRide | Pipeline orchestration layer for all 10 nodes; vendor/ contains cloned rocketride-server for reference; backend pipelines/ structure follows their node pattern |
