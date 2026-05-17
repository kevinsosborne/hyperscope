# Hyperscope — built on RocketRide

This project is a **RocketRide-native application** authored in **Google Antigravity IDE**. Every analytical pipeline that powers the UI is defined as a `.pipe` file in the RocketRide pipeline format and executed by the RocketRide runtime.

## RocketRide pipelines in this repo

Three pipelines, all live + visible in Antigravity:

| Pipeline | File | What it does |
|---|---|---|
| **Facility analyzer** | [`backend/pipelines/hyperscope-facility.pipe`](backend/pipelines/hyperscope-facility.pipe) | 10-node orchestrator: atlas lookup → meeting hunter → transcripts fetch → news fetch → concern extractor → concern classifier → mitigation tracker → best-practices auditor → facility synthesizer → operator ranker. Runs on `POST /pipeline/run/facility {facility_id}` and streams progress via SSE on `/pipeline/stream/{job_id}`. |
| **Site suitability** | [`backend/pipelines/hyperscope-suitability.pipe`](backend/pipelines/hyperscope-suitability.pipe) | 5-node pipeline for hypothetical site evaluation. Currently dormant (suitability popover removed from UI). |
| **Atlas Chat agent** | [`backend/pipelines/hyperscope-atlas-chat.pipe`](backend/pipelines/hyperscope-atlas-chat.pipe) | Tool-calling agent that powers the AskAtlas chat. Dispatches to SQL queries, news search, Vertex RAG retrieval. |

## Where the RocketRide framework is visible at runtime

- **Pipeline tab on every facility panel** displays the RocketRide node graph live during SSE-streamed execution. The header text reads "RocketRide Pipeline" with a "live LLMs" / "cached replay" badge per run.
- **GET `/pipeline/source/{name}`** backend route serves the raw `.pipe` JSON. Used by the frontend "View .pipe source" link to expose the underlying RocketRide definition.
- **Header link "Built w/ RocketRide"** in the main app navigation links to the RocketRide-server repo on GitHub.
- **AskAtlas chat** uses the RocketRide agent-orchestration pattern (Atlas Chat .pipe file) to dispatch tool calls.

## Architecture map

```
Frontend (Next.js 16, Cloud Run rev 00007)
        ↓ POST /pipeline/run/facility
Backend (FastAPI, Cloud Run rev 00007)
        ↓ run_pipeline_async()
RocketRide runtime executes hyperscope-facility.pipe
        ├─ agent_rocketride_orchestrator (Claude Opus 4.7)
        ├─ tool_http_youtube_transcripts
        ├─ tool_http_vertex_rag (cross-checks Loudoun overlay, JLARC, PWC DCOZO)
        ├─ agent_concern_researcher (Gemini 2.5 Flash)
        ├─ agent_best_practices_auditor (Gemini 2.5 Pro + RAG)
        ├─ agent_facility_synthesizer (Gemini 2.5 Pro)
        └─ agent_operator_ranker (Claude Opus)
        ↓ SSE events emitted at each node boundary
Frontend renders RocketRide node graph live + refreshes tabs
```

## Authored in Antigravity IDE

`.pipe` files were edited interactively in Antigravity IDE. Antigravity's RocketRide integration provides:
- Live node-graph visualization of `.pipe` files
- Inline agent prompt editing
- Step-through debugging on local pipeline runs
- One-click pipeline upload to RocketRide cloud runtime

## Vendor reference

The RocketRide-server source is cloned at `vendor/rocketride-server/` (gitignored). Reference implementations:
- `vendor/awesome-rocketride/` — example pipelines + patterns
- `vendor/rocketride-workshops/` — getting-started materials
- `vendor/adk-samples/` — Agent Development Kit samples

## To inspect or replay a pipeline

```bash
# Read the facility pipeline JSON directly
curl https://hyperscope-backend-797247445957.us-east5.run.app/pipeline/source/facility

# Trigger a live pipeline run (bypasses cache, hits real LLMs)
curl -X POST 'https://hyperscope-backend-797247445957.us-east5.run.app/pipeline/run/facility?live=1' \
  -H 'Content-Type: application/json' -d '{"facility_id": 82}'

# Subscribe to live SSE stream of pipeline progress
curl -N 'https://hyperscope-backend-797247445957.us-east5.run.app/pipeline/stream/{job_id}'
```
