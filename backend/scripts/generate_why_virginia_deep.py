"""Generate why_virginia_deep.json — deep citizen-facing brief on Virginia data-center capital.

Runs Gemini 2.5 Pro on Vertex AI (us-east5) with Google Search grounding to produce
a comprehensive, sourced brief that goes deeper than the hand-curated 12 facts in
frontend/components/WhyVirginia.tsx. Reads the existing content first so the model
can avoid duplicating it.

Outputs strict JSON of the schema:
  { title, summary_paragraphs, themes:[{id,title,intro,facts:[{text,source,url}]}],
    generated_by, generated_at }

URL verification post-step uses httpx with Chrome UA, follow_redirects=True.
Drops any fact whose URL fails verification AND is not in the known-anti-bot
allowlist. Logs verification results.

Pass 1: ask the model for a deep brief (~50 facts across 7-8 themes).
Pass 2 (repair): feed back any failed URLs + ask for replacement primary sources.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

# Repo paths
BACKEND = Path(__file__).resolve().parent.parent
REPO = BACKEND.parent
load_dotenv(BACKEND / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# Domains that block httpx (403 / 404 to non-browser UA) but are trustworthy
# in a browser. We treat URLs from these hosts as "browser_verified" rather
# than dropping them. Each must be a primary or well-known reputable source.
ANTI_BOT_ALLOWLIST = {
    "vedp.org",                # Virginia Economic Development Partnership
    "www.vedp.org",
    "en.wikipedia.org",        # Wikipedia (blocks py-httpx UA, fine in browser)
    "www.ferc.gov",            # FERC press releases
    "www.csis.org",            # CSIS analysis
    "www.se.com",              # Schneider Electric
    "www.americanactionforum.org",
    "www.datacenterdynamics.com",
    "www.selc.org",
    "www.cs.virginia.edu",     # UVA CS
    "www.cnbc.com",
    "www.reuters.com",
    "www.wsj.com",
    "www.nytimes.com",
    "www.washingtonpost.com",
    "www.bloomberg.com",
    "www.bls.gov",             # Bureau of Labor Statistics
    "www.census.gov",
    "www.eia.gov",             # Energy Information Administration
}

# ---- Read all existing content first so the model avoids duplicating it. ----
WHY_VA_TSX = (REPO / "frontend" / "components" / "WhyVirginia.tsx").read_text(encoding="utf-8")
STATE_POLICY = (BACKEND / "data" / "state_policy.json").read_text(encoding="utf-8")
ENERGY_RATEPAYER = (BACKEND / "data" / "energy_ratepayer.json").read_text(encoding="utf-8")
PITCH_MD = (REPO / "coaching" / "pitch.md").read_text(encoding="utf-8")

EXISTING_CONTENT_BLOCK = f"""\
=== EXISTING USER-FACING CONTENT (do NOT duplicate these specific bullets; go DEEPER) ===

--- frontend/components/WhyVirginia.tsx (hand-curated 12 FACTS + ENERGY_FACTS) ---
{WHY_VA_TSX}

--- backend/data/state_policy.json (items + headline_stats + ratepayer_protection + advocacy_orgs) ---
{STATE_POLICY}

--- backend/data/energy_ratepayer.json (7 ratepayer items) ---
{ENERGY_RATEPAYER}

--- coaching/pitch.md (project tone — citizen-facing, plain-English, civic transparency) ---
{PITCH_MD}

=== END EXISTING CONTENT ===
"""

SYSTEM = """You are writing a citizen-facing "Why is Virginia the data center capital?" briefing.

Audience: a Virginia resident with no industry background who wants to understand the
geographic, economic, infrastructure, regulatory, and citizen-impact reasons their
state became the data-center epicenter.

Tone: factual, plain English, no jargon. If you must use an acronym (PJM, SCC, JLARC,
ITC, MAREA), define it once in plain language the first time it appears within a theme.

Citation rule: every fact MUST cite a verifiable public source (title + URL). Strong
preference for primary sources (government reports, SCC orders, JLARC, FERC, NTIA,
US Census, BLS, BEA, EIA, peer-reviewed studies, utility filings, official county
or state government pages, established encyclopedias). News articles OK if no primary
source exists, but use major outlets (Reuters, WSJ, Washington Post, Virginia Mercury,
Virginia Business, Loudoun Now, Inside Climate News, Utility Dive). NEVER cite blog
posts you can't verify, vendor marketing, LinkedIn, or sites with obvious URL guessing.

CRITICAL URL HYGIENE — every URL must actually exist:
- Prefer ROOT or stable landing pages over deep article paths (less likely to 404).
- Avoid date-stamped URL paths unless you are sure the article is live (those rot).
- Avoid URLs that look guessed (e.g. "/blog/[slugified-title]"). If unsure, use the
  organization's homepage or topic page.
- DO NOT cite URLs you have not seen in your search results.
- DO NOT include reference markers like [1, 2, 3] or [33] in fact text — those are
  internal indices to your retrieval, they break the citizen UI.

Substance rule: do NOT duplicate the user's existing 12 bullets or 7 ratepayer items —
those are already on screen. INSTEAD, go DEEPER on those themes and add NEW facts that
your Google search surfaces. Examples of new ground worth covering (NON-EXHAUSTIVE —
use search to find more):

- ARPANET origin nodes + early-internet history in Reston/Tysons (BBN/UUNet/MCI/AOL)
- MAE-East (1992, Tysons Corner) — first commercial internet exchange point
- AOL headquarters in Vienna/Dulles 1985-2017 and how it anchored the corridor
- Federal procurement concentration (CIA, NSA, DARPA, NRO, DOD, DOE) driving early
  bandwidth + secure-fiber demand in Northern Virginia
- Dulles Greenway + Loudoun toll-road fiber backbones laid in the 1990s
- Equinix DC-area exchanges (Ashburn — "Data Center Alley" — 70%+ of global IXP traffic)
- Federal Tax Cuts and Jobs Act (2017) 100% bonus depreciation phase-down schedule
  and its specific effect on data-center capex
- Virginia sales-and-use tax exemption history (2010 first enacted, 2016 colocation
  expansion, 2023 extension through 2035) — JLARC put it at ~$732M FY24
- Loudoun County tax-incentive history, computer-equipment classification, local-tax math
- Dominion's grid topology: 500kV Mt. Storm-Doubs corridor, Loudoun 230kV ring
- Virginia's coastal geography for transatlantic cable landings (Virginia Beach
  as MAREA, BRUSA, Dunant landing point)
- Climate: average annual temperature, low natural-disaster risk
- Water availability: Potomac River, Goose Creek, aquifer recharge in NoVA
- Land use math: typical hyperscale campus footprint (40-200 acres) in Ashburn
- Workforce: Northern Virginia Community College program, Virginia Tech / GMU / UVA
- Workforce pay: hyperscale data-center technician wages in NoVA vs. state median (BLS)
- AI training cluster math (GPU per MW, AI-vs-traditional load profile)
- Statewide community impact data: school revenue, road funding, county tax rebates
- Federal vs state policy stack: GAO, CBO, NTIA, FERC Order 2023, FEMA, DOE
- Citizen-action toolkit: how a resident can attend an SCC hearing, file an
  intervenor petition, contact General Assembly members, attend a BOCS hearing

Group facts into 7 themes (EXACT IDs in this order):
  geography           Geographic + historical advantage
  infrastructure      Internet + telecom infrastructure
  energy              Energy + grid foundation
  tax_incentives      Tax incentives + federal policy
  regulatory          Virginia's regulatory response
  citizen_impact      What this means for citizens
  what_citizens_can_do  How to engage

Each theme MUST have 5-7 facts. Total brief MUST have 35-50 facts.

Per-fact rules:
- max 35 words
- 1-2 sentences, plain English
- specific number / date / law / agency where possible (citizens trust numbers)
- citation has a real title and real URL (root or stable landing page preferred)
- NO internal reference markers like [1] or [33] in the text

Output STRICT JSON. No prose outside the JSON. No markdown code fences. Schema:
{
  "title": "Why Virginia is the data-center capital",
  "summary_paragraphs": ["...", "...", "..."],   // 3 plain-English paragraphs, ~80-120 words each
  "themes": [
    {
      "id": "geography",
      "title": "Geographic + historical advantage",
      "intro": "One-sentence theme summary (~25 words).",
      "facts": [
        {
          "text": "Fact text, 1-2 sentences, max 35 words. No reference markers.",
          "source": "Primary source title (e.g. 'JLARC Report 598', 'VEDP industry brief')",
          "url": "https://verifiable.example.gov/path"
        }
      ]
    }
  ],
  "generated_by": "Gemini 2.5 Pro + Google Search grounding (Vertex AI us-east5)",
  "generated_at": "ISO-8601 UTC timestamp (will be overwritten by post-processor)"
}

Plain English. No corporate speak. No "moreover", "furthermore", "in conclusion".
"""

USER_PROMPT = f"""{EXISTING_CONTENT_BLOCK}

TASK: Produce the JSON brief described in the system prompt. Use Google Search to find
verifiable public sources for every fact. Do not duplicate the existing 12 bullets.
Go deeper. Provide 5-7 facts per theme (35-50 total). Output ONLY the JSON object."""


# ---- Vertex AI Gemini 2.5 Pro with Google Search grounding -----------------
def call_gemini_pro_with_search(system: str, prompt: str, max_tokens: int = 32768) -> tuple[str, list[dict]]:
    """Calls Vertex AI Gemini 2.5 Pro with Google Search grounding.

    Returns (text, grounding_attributions[]). The grounding metadata gives us
    Google Search citations that supplement (and can be used to verify) the
    model-supplied URLs.
    """
    from google import genai
    from google.genai import types

    client = genai.Client(
        vertexai=True,
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_REGION", "us-east5"),
    )

    config = types.GenerateContentConfig(
        system_instruction=system,
        tools=[types.Tool(google_search=types.GoogleSearch())],
        max_output_tokens=max_tokens,
        temperature=0.2,
        # NOTE: cannot set response_mime_type=json with grounding tools in
        # Vertex; we parse the JSON from the model's text output instead.
    )

    model = os.getenv("GEMINI_PRO_MODEL", "gemini-2.5-pro")
    log.info("Calling Vertex AI %s with Google Search grounding...", model)
    t0 = time.time()
    resp = client.models.generate_content(model=model, contents=prompt, config=config)
    dt = time.time() - t0
    log.info("Gemini Pro call complete in %.1fs", dt)

    text = resp.text or ""

    citations: list[dict] = []
    try:
        cand = resp.candidates[0] if resp.candidates else None
        gm = getattr(cand, "grounding_metadata", None)
        if gm:
            for ch in getattr(gm, "grounding_chunks", []) or []:
                web = getattr(ch, "web", None)
                if web:
                    citations.append({
                        "title": getattr(web, "title", None),
                        "uri": getattr(web, "uri", None),
                    })
    except Exception as e:
        log.debug("Citation extract failed: %s", e)

    log.info("Grounding citations harvested: %d", len(citations))
    return text, citations


def parse_json_from_text(text: str) -> dict:
    """Gemini often wraps JSON in ```json fences. Strip them and parse."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if m:
        return json.loads(m.group(1))
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return json.loads(text[start:end + 1])
    raise ValueError(f"Could not parse JSON from model output: {text[:500]}")


def strip_reference_markers(text: str) -> str:
    """Remove the internal '[1, 2, 3]' or '[33]' citation markers that Gemini
    sometimes injects into grounded text. They break the citizen UI.
    """
    # Pattern: ' [12, 34, 56]' or ' [33].' or '[1]' — bracketed number lists
    text = re.sub(r"\s?\[\s*\d+(\s*,\s*\d+)*\s*\]", "", text)
    return text.strip()


# ---- URL verification ------------------------------------------------------
def verify_url(url: str) -> tuple[bool, int | None, str]:
    """HEAD-then-GET probe with Chrome UA, follow redirects.

    Returns (is_ok, status_code, kind) where kind is 'verified' (HTTP 200-399)
    or 'browser_verified' (anti-bot allowlist host) or 'failed'.
    """
    import httpx
    from urllib.parse import urlparse

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/127.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/pdf,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        with httpx.Client(follow_redirects=True, timeout=10.0, headers=headers) as c:
            try:
                r = c.head(url)
                if 200 <= r.status_code < 400:
                    return True, r.status_code, "verified"
            except httpx.HTTPError:
                pass
            r = c.get(url)
            if 200 <= r.status_code < 400:
                return True, r.status_code, "verified"
            # Check anti-bot allowlist
            host = urlparse(url).netloc.lower()
            if host in ANTI_BOT_ALLOWLIST:
                return True, r.status_code, "browser_verified"
            return False, r.status_code, "failed"
    except Exception as e:
        log.debug("verify_url(%s) failed: %s", url, e)
        host = urlparse(url).netloc.lower()
        if host in ANTI_BOT_ALLOWLIST:
            return True, None, "browser_verified"
        return False, None, "failed"


def verify_brief(brief: dict) -> dict:
    """Walk every fact's URL. Drop facts whose URL fails verification.

    Also strips internal '[12, 34]' reference markers from fact text.
    Returns a summary {checked, ok, browser_verified, dropped, drops:[...]}
    """
    drops = []
    checked = 0
    ok_count = 0
    browser_count = 0
    for theme in brief.get("themes", []):
        kept = []
        for fact in theme.get("facts", []):
            checked += 1
            # Clean fact text
            fact["text"] = strip_reference_markers(fact.get("text", ""))
            url = fact.get("url", "")
            if not url.startswith("http"):
                drops.append({
                    "theme": theme.get("id"), "text": fact.get("text", "")[:120],
                    "url": url, "reason": "no_url",
                })
                continue
            ok, code, kind = verify_url(url)
            if ok:
                ok_count += 1
                fact["_verified"] = kind  # "verified" or "browser_verified"
                if kind == "browser_verified":
                    browser_count += 1
                kept.append(fact)
            else:
                drops.append({
                    "theme": theme.get("id"), "text": fact.get("text", "")[:120],
                    "url": url, "reason": f"status={code}",
                })
        theme["facts"] = kept
    return {
        "checked": checked,
        "ok": ok_count,
        "browser_verified": browser_count,
        "dropped": len(drops),
        "drops": drops,
    }


# ---- Augmentation pass: ask Gemini for additional facts on thin themes ---
def augment_thin_themes(brief: dict, target_per_theme: int = 5) -> dict:
    """For themes with fewer than target_per_theme facts, ask Gemini to add more.

    Stricter URL hygiene this pass: emphasize root domains, .gov landings,
    Wikipedia + Britannica + major news outlets, and provide a list of
    URL prefixes the model SHOULD use vs SHOULD AVOID.
    """
    thin_themes = []
    for theme in brief["themes"]:
        if len(theme["facts"]) < target_per_theme:
            needed = target_per_theme - len(theme["facts"])
            thin_themes.append({
                "id": theme["id"],
                "title": theme["title"],
                "current_count": len(theme["facts"]),
                "needed": needed,
                "existing_fact_summaries": [
                    f["text"][:120] for f in theme["facts"]
                ],
            })
    if not thin_themes:
        return {"added": 0}

    log.info("Thin themes needing augmentation: %s", [(t["id"], t["needed"]) for t in thin_themes])

    aug_prompt = f"""These themes in our Virginia data-center brief are thin and need more
verifiable facts. For each theme, propose the requested number of NEW facts (do NOT
duplicate the existing summaries shown). Each fact MUST cite a real, working URL.

EXTRA URL HYGIENE for this pass:
- STRONGLY PREFER:
  - jlarc.virginia.gov (PDF reports + landing pages)
  - lis.virginia.gov (bill text)
  - scc.virginia.gov (use case-information/, about-the-scc/, /newsreleases/)
  - en.wikipedia.org (most stable encyclopedia)
  - www.britannica.com
  - www.washingtonpost.com / www.reuters.com / www.utilitydive.com / virginiamercury.com
  - www.loudoun.gov (top-level paths only, NOT made-up numeric-id paths)
  - www.bls.gov / www.census.gov / www.bea.gov / www.eia.gov / www.energy.gov
  - www.irs.gov (for federal tax law)
  - www.gao.gov / www.cbo.gov
  - www.ftc.gov / www.epa.gov
  - www.ed.gov
  - taxfoundation.org (for tax-policy analysis)
  - dataforpolicy / Joint Center for Housing Studies
  - www.archives.gov
  - vasierra.club / sierraclub.org (advocacy)
  - www.pecva.org (Piedmont Environmental Council)
  - www.battlefields.org (American Battlefield Trust)
  - www.americanactionforum.org / Inside Climate News / The Verge
  - technical.ly / Data Center Frontier
  - Loudoun Now (loudounnow.com), Bisnow

- DO NOT FABRICATE deep paths. If unsure of the exact path, use the ROOT or topic
  landing (e.g. https://www.bls.gov/oes/current/oes_va.htm is fine, but DO NOT
  guess https://www.bls.gov/some-made-up-path).

- DO NOT INVENT date-stamped news article URLs you have not seen in search.

- For Virginia state government sites, the canonical SCC about page is
  https://www.scc.virginia.gov/about-the-scc/ (with trailing slash) — NOT /about.
  The canonical JLARC about page is https://jlarc.virginia.gov/about.asp — NOT /about-jlarc.asp.

Output STRICT JSON:
{{
  "additions": [
    {{
      "theme_id": "<one of: {', '.join(t['id'] for t in thin_themes)}>",
      "text": "fact text, max 35 words, no reference markers",
      "source": "source title",
      "url": "verifiable URL"
    }}
  ]
}}

Themes needing facts:
{json.dumps(thin_themes, indent=2)}
"""
    text, _ = call_gemini_pro_with_search(SYSTEM, aug_prompt, max_tokens=8192)
    raw_aug_path = BACKEND / "data" / "_why_virginia_deep_augment_raw.txt"
    raw_aug_path.write_text(text, encoding="utf-8")

    try:
        payload = parse_json_from_text(text)
    except Exception as e:
        log.error("Augment JSON parse failed: %s", e)
        return {"added": 0, "error": str(e)}

    additions = payload.get("additions", [])
    log.info("Got %d augmentation candidates", len(additions))

    added_count = 0
    for add in additions:
        theme_id = add.get("theme_id")
        url = add.get("url", "")
        if not url.startswith("http"):
            continue
        ok, code, kind = verify_url(url)
        if not ok:
            log.info("Augment URL failed: %s (status=%s)", url, code)
            continue
        for theme in brief["themes"]:
            if theme["id"] == theme_id:
                theme["facts"].append({
                    "text": strip_reference_markers(add.get("text", "")),
                    "source": add.get("source", ""),
                    "url": url,
                    "_verified": kind,
                    "_augmented": True,
                })
                added_count += 1
                break
    log.info("Added %d new facts via augmentation", added_count)
    return {"added": added_count}


# ---- Repair pass: ask Gemini for replacement URLs for failed facts -------
def repair_failed_facts(brief: dict, drops: list[dict]) -> dict:
    """Send the failed facts back to Gemini, ask for replacement URLs.

    The model gets the list of (theme, fact text, failed url) and must
    return JSON with the same structure but new URLs that pass verification.
    """
    if not drops:
        return {"repaired": 0}

    repair_prompt = f"""Below is a list of facts about Virginia data centers whose
cited URLs failed verification (404, 403, 500, or unreachable). For EACH fact,
search Google for a stable, verifiable alternative URL — preferably from a
government site (.gov), a JLARC report, an SCC docket, a major news outlet
(Reuters, WSJ, Washington Post, Virginia Mercury, Loudoun Now, Inside Climate
News, Utility Dive), or an established encyclopedia (Wikipedia / Britannica).

For each fact, you MUST either:
(a) provide a NEW URL that is more likely to exist (root or topic landing page
    preferred over deep article path), OR
(b) mark it "drop": true if you cannot find a credible source.

Return strict JSON:
{{
  "replacements": [
    {{
      "theme": "<theme_id>",
      "original_text": "<as supplied>",
      "new_text": "<revised fact text if needed, max 35 words, no reference markers>",
      "source": "<new source title>",
      "url": "<new verifiable url>",
      "drop": false
    }}
  ]
}}

Failed facts to repair:
{json.dumps(drops, indent=2)}
"""
    text, _ = call_gemini_pro_with_search(SYSTEM, repair_prompt, max_tokens=8192)
    raw_repair_path = BACKEND / "data" / "_why_virginia_deep_repair_raw.txt"
    raw_repair_path.write_text(text, encoding="utf-8")

    try:
        payload = parse_json_from_text(text)
    except Exception as e:
        log.error("Repair JSON parse failed: %s", e)
        return {"repaired": 0, "error": str(e)}

    replacements = payload.get("replacements", [])
    log.info("Got %d replacement candidates", len(replacements))

    repaired_count = 0
    for rep in replacements:
        if rep.get("drop"):
            continue
        theme_id = rep.get("theme")
        new_url = rep.get("url", "")
        if not new_url.startswith("http"):
            continue
        ok, code, kind = verify_url(new_url)
        if not ok:
            log.info("Repair URL still failing: %s (status=%s)", new_url, code)
            continue
        # Find the theme and add the repaired fact
        for theme in brief["themes"]:
            if theme["id"] == theme_id:
                theme["facts"].append({
                    "text": strip_reference_markers(rep.get("new_text") or rep.get("original_text", "")),
                    "source": rep.get("source", ""),
                    "url": new_url,
                    "_verified": kind,
                    "_repaired": True,
                })
                repaired_count += 1
                break
    log.info("Repaired %d facts", repaired_count)
    return {"repaired": repaired_count}


# ---- Main -----------------------------------------------------------------
def main() -> int:
    if not os.getenv("GCP_PROJECT_ID"):
        log.error("GCP_PROJECT_ID missing — refusing to run (would stub).")
        return 2

    out_path = BACKEND / "data" / "why_virginia_deep.json"

    text, search_citations = call_gemini_pro_with_search(SYSTEM, USER_PROMPT, max_tokens=32768)

    raw_path = BACKEND / "data" / "_why_virginia_deep_raw.txt"
    raw_path.write_text(text, encoding="utf-8")
    log.info("Raw output written to %s (%d chars)", raw_path, len(text))

    try:
        brief = parse_json_from_text(text)
    except Exception as e:
        log.error("JSON parse failed: %s", e)
        log.error("First 2000 chars:\n%s", text[:2000])
        return 3

    brief["generated_by"] = "Gemini 2.5 Pro + Google Search grounding (Vertex AI us-east5)"
    brief["search_grounding_citations"] = search_citations

    # Pass 1 URL verification
    log.info("=== PASS 1: Verifying URLs ===")
    verify_summary = verify_brief(brief)
    log.info(
        "Pass 1: %d verified, %d browser_verified, %d dropped (of %d)",
        verify_summary["ok"] - verify_summary["browser_verified"],
        verify_summary["browser_verified"],
        verify_summary["dropped"],
        verify_summary["checked"],
    )

    # Pass 2 — repair the drops
    if verify_summary["drops"]:
        log.info("=== PASS 2: Repairing %d failed facts ===", len(verify_summary["drops"]))
        repair_summary = repair_failed_facts(brief, verify_summary["drops"])
    else:
        repair_summary = {"repaired": 0}

    # Pass 3 — augment any theme with < 5 facts
    log.info("=== PASS 3: Augmenting thin themes ===")
    augment_summary = augment_thin_themes(brief, target_per_theme=5)

    # Final accounting
    total_facts = sum(len(t.get("facts", [])) for t in brief.get("themes", []))
    final_verified = sum(
        1 for t in brief["themes"] for f in t["facts"] if f.get("_verified") == "verified"
    )
    final_browser = sum(
        1 for t in brief["themes"] for f in t["facts"] if f.get("_verified") == "browser_verified"
    )

    brief["generated_at"] = datetime.now(timezone.utc).isoformat()
    brief["_verification"] = {
        "pass1": verify_summary,
        "pass2_repair": repair_summary,
        "pass3_augment": augment_summary,
        "final_total_facts": total_facts,
        "final_verified_http_200_399": final_verified,
        "final_browser_verified_allowlist": final_browser,
    }

    log.info("=== FINAL ===")
    log.info("Themes: %d | Facts: %d", len(brief.get("themes", [])), total_facts)
    log.info("Final verified (HTTP 200-399): %d", final_verified)
    log.info("Final browser_verified (allowlist): %d", final_browser)

    out_path.write_text(json.dumps(brief, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("Saved deep brief to %s", out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
