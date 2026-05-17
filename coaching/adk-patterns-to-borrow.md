# ADK Deep Search Agent — Patterns to borrow

Cloned reference: `vendor/adk-samples/python/agents/deep-search/`

Day 2 polish ideas, ranked by demo lift / build cost:

## 1. Citation replacement callback (HIGH lift, LOW cost)

Their pattern (`app/agent.py:citation_replacement_callback`):
```python
def citation_replacement_callback(callback_context: CallbackContext, ...):
    # After synthesizer returns text with [1], [2], [3]...
    # Replace each marker with linked source URL from collected_sources state
```

**Apply to:** `facility_synthesizer` agent (Claude Sonnet) — its 3-paragraph brief already uses `[1]` `[2]` markers. Auto-replace those with HTML anchors pointing to:
- `[1]` → meeting YouTube deep-link
- `[2]` → news article URL
- `[3]` → Vertex RAG-retrieved policy doc

Bonus: render in FacilityPanel.tsx as clickable inline links. Visible polish judges notice.

**Build cost:** ~30 min — add a post-process step in `pipelines/runner.py:_node_facility_synthesizer`.

## 2. EscalationChecker for AskAtlas HITL (MEDIUM lift, MEDIUM cost)

Their pattern: `class EscalationChecker(BaseAgent)` — examines partial answer, decides whether to ask user a clarifying question OR proceed.

**Apply to:** AskAtlas chat sidebar — when user asks "data centers in PWC", agent could escalate: "Do you mean PW Digital Gateway specifically or all 16 facilities in Prince William County?"

**Build cost:** ~1 hr. Add a 2nd Gemini call before final answer w/ "should I ask for clarification?" prompt + render the clarifying Q in chat UI.

## 3. Pydantic IO models (LOW lift, MEDIUM cost)

Their pattern:
```python
class SearchQuery(BaseModel):
    query: str = Field(description="...")
    rationale: str = Field(description="...")

class Feedback(BaseModel):
    is_sufficient: bool
    follow_ups: list[str]
```

Each agent's input/output is a Pydantic model. ADK enforces schema at runtime.

**Apply to:** Replace our raw `json.loads(...)` pattern in `runner.py` with `Concern`, `Mitigation`, `AxisScore` Pydantic models. Better type safety, validation, debug experience.

**Build cost:** ~1 hr to model-ify all 10 nodes. Marginal demo lift but cleaner code review story.

## 4. LoopAgent for adaptive deep research (HIGH lift, HIGH cost)

Their pattern:
```python
research_loop = LoopAgent(
    sub_agents=[search_agent, reflect_agent, EscalationChecker()],
    max_iterations=5,
)
```

The agent loops until EscalationChecker returns "sufficient" (or max_iterations).

**Apply to:** Concern Researcher could keep searching county records / news until it's collected ≥10 concerns spanning ≥3 categories. Currently we fetch a fixed 3 meetings + extract once.

**Build cost:** 2-3 hrs. Refactor pipelines/runner.py. Risk of breaking working pipeline.

**Recommendation:** SKIP for hackathon. Mention in pitch as future direction.

## 5. SequentialAgent / `google.adk.agents` framework (HIGH lift if used end-to-end, HIGH cost if migrating now)

Their pattern: top-level agent is a `SequentialAgent([plan, search_loop, synthesize])`.

If we'd started w/ ADK from Day 1, our 10-node pipeline would be 1 SequentialAgent + 3 sub-agents. Cleaner code.

**Migration cost now:** 4-6 hrs full rewrite. NOT worth it Day 1.

**Alternative:** in pitch, show our `hyperscope-facility.pipe` (RocketRide native) alongside the ADK SequentialAgent pattern. Same architecture, different runtime. Frames us as "ADK-pattern aligned."

## Demo-pitch language to use

"Our 9-agent pipeline follows the same plan-search-reflect-synthesize pattern Google demonstrates in their ADK Deep Search reference architecture, implemented as native RocketRide pipelines you can open in Antigravity."

## What we already have that matches Deep Search

| Deep Search element | Hyperscope equivalent |
|---|---|
| `LlmAgent(google_search tool)` | Meeting Hunter agent w/ youtube-discovery |
| `LlmAgent(grounded_synthesizer)` | Best-Practices Auditor w/ Vertex RAG |
| `LoopAgent` + EscalationChecker | (Not implemented — see #4) |
| Frontend: streaming research progress | PipelineGraph SSE component |
| Backend: FastAPI + ADK runtime | FastAPI + RocketRide runtime |
| HITL plan approval | (Not implemented — see #2) |
| Citation tracking | `meetings` + `concerns` tables + curated source URLs |

## Action items if Day 2 has slack

- [ ] Implement #1 (citation replacement) — easy win
- [ ] Maybe #2 (HITL for AskAtlas) — judges love HITL
- [ ] Skip #3, #4, #5 — too disruptive

If skipping all: add the pitch language above. Doc this file as "we evaluated ADK Deep Search patterns and applied / deferred them based on hackathon timeline."
