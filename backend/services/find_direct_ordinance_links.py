"""Replace landing-page ordinance links in county_data.json with DIRECT URLs
to the actual ordinance section text.

For each ordinance entry under `ordinances.existing[*]` and `ordinances.in_progress[*]`
in `backend/data/county_data.json`, we:

  1. Read the entry: name, section, link (current landing page).
  2. Call Vertex AI Gemini 2.5 Pro w/ google_search grounding to find a DIRECT
     URL to the section text — municode anchor, ecode360 anchor, PDF page anchor,
     or the actual ordinance section page (NOT the zoning department homepage).
  3. Validate the URL with httpx HEAD/GET using a Chrome User-Agent. Accept if
     it returns 200-399. If the host returns 403 (anti-bot), keep the URL but
     flag with `_verification.browser_verified=true` so the frontend can know it
     was unverified by httpx.
  4. Update the entry's `link` field, store the old URL in `_landing_page`.

Results are cached to `backend/data/cache/ordinance_link_resolution.json` so
re-runs skip already-resolved entries.

Run:
    .venv/Scripts/python.exe -m services.find_direct_ordinance_links

Costs ~$2 for 30 ordinance entries via gemini-2.5-pro + Google Search grounding.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv

log = logging.getLogger("find_direct_ordinance_links")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BACKEND_DIR = Path(__file__).resolve().parent.parent
COUNTY_DATA_PATH = BACKEND_DIR / "data" / "county_data.json"
CACHE_DIR = BACKEND_DIR / "data" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
RESOLUTION_LOG_PATH = CACHE_DIR / "ordinance_link_resolution.json"

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

# Hosts known to anti-bot 403 every script — accept URL anyway, flag for browser_verified
ANTI_BOT_HOSTS = {
    "ecode360.com",
    "www.ecode360.com",
    "vedp.org",
    "www.vedp.org",
    "library.municode.com",  # sometimes 403s scripted GET; we treat as anti-bot
    "www.frederickcountyva.gov",  # rejects scripted GETs w/ 403
    "frederickcountyva.gov",
    "www.fauquiercounty.gov",  # rejects scripted GETs w/ 403
    "fauquiercounty.gov",
    "www.pwcva.gov",  # rejects scripted GETs w/ 403
    "pwcva.gov",
}

# Hosts that are NEVER acceptable — they're landing pages, not section text
LANDING_HOSTS = {
    # Direct department homepages we explicitly want to replace
}

# Patterns that flag a URL as a department landing page (NOT a section anchor).
# Designed to catch bare department homepages, not content-specific subject pages.
LANDING_PAGE_PATTERNS = [
    # /Zoning, /Planning, /datacenters single-page department roots
    re.compile(r"^https?://[^/]+/(Zoning|Planning|planning|datacenters|Data-Centers|DataCenters|agendacenter|AgendaCenter)/?$",
               re.IGNORECASE),
    # /department/planning-office (PWC pattern), bare
    re.compile(r"^https?://[^/]+/department/planning-office/?$"),
    # /planning-development/zoning (Fairfax pattern), bare
    re.compile(r"^https?://[^/]+/planning-development/zoning/?$"),
    # /planning-development/fairfax-county-comprehensive-plan (Fairfax CP landing)
    re.compile(r"^https?://[^/]+/planning-development/fairfax-county-comprehensive-plan/?$"),
    # /planning_and_zoning/index.php (Stafford pattern), bare
    re.compile(r"^https?://[^/]+/government/departments_p-z/planning_and_zoning/index\.php$"),
    # /XXXX/Planning-Zoning or /XXXX/Zoning (Spotsylvania, King George, Caroline pattern)
    # — these are CivicEngage IDs for the bare planning department page.
    re.compile(r"^https?://[^/]+/[0-9]+/(Planning-Zoning|Zoning|Zoning-Ordinance|Planning|Planning-Commission|Planning-and-Zoning)/?$",
               re.IGNORECASE),
    # /department/planning-office/{anything} where anything is a department page
    # (pw-digital-gateway, zoning-text-amendments, etc.) — these are PWC pseudo-landing pages.
    re.compile(r"^https?://[^/]+/department/planning-office/(pw-digital-gateway|zoning-text-amendments)/?$",
               re.IGNORECASE),
]


# ---------------------------------------------------------------------------
# Gemini system prompt — find direct section URL
# ---------------------------------------------------------------------------
LINK_FINDER_SYS_PROMPT = """You are a civic-tech research agent. Your job is to find
the SINGLE BEST DIRECT URL that opens to the actual text of a Virginia county
data-center ordinance section. Be aggressive, persistent, and exhaustive — use
google_search at least 4-5 times for every entry before answering.

You will be given the county, the ordinance name, the ordinance section number
(e.g. "Zoning Ordinance §5.05"), and the current placeholder URL (which is
usually a department landing page).

ACCEPTABLE URL FORMATS — in order of preference:

  1. A municode URL with a node anchor:
     https://library.municode.com/va/{county}_county/codes/code_of_ordinances?nodeId={NODE}
     The nodeId MUST be a section/article/division code (not just the root).
     Example: ?nodeId=PTIIITHCO_CH24ZO_ARTII_DIV1_S24-4338DACE
  2. An ecode360 URL — even the root (which has a sidebar tree of sections):
     https://ecode360.com/{CODE}
     Better: https://ecode360.com/{CODE}#{NODE-ANCHOR-ID}
     Example: https://ecode360.com/FR2989#FR2989-165-204.41
  3. A PDF with a page anchor:
     https://county.gov/DocumentCenter/View/{ID}#page={N}
     https://county.gov/.../{file}.pdf#page={N}
  4. Legistar / OneNote / specific subject-matter page on the county website
     (e.g. https://www.loudoun.gov/5608/Data-Center-Standards-Locations or
     a specific ZTA/ZOAM page on the planning office site).
  5. lis.virginia.gov state code section for state-level references.

UNACCEPTABLE — DO NOT RETURN:
- Bare zoning department homepages — https://www.loudoun.gov/Zoning,
  https://www.loudoun.gov/2862/Zoning, https://www.pwcva.gov/department/planning-office,
  https://www.fairfaxcounty.gov/planning-development/zoning,
  https://henrico.us/planning, https://staffordcountyva.gov/planning,
  https://www.spotsylvania.va.us/690/Planning-Zoning,
  https://www.mecklenburgva.com/348/Planning-Commission,
  https://co.caroline.va.us/270/Zoning-Ordinance,
  https://library.municode.com/va/{county}_county/codes/code_of_ordinances (the
  bare code root with no nodeId — only acceptable if no deeper anchor exists).
- Google search results pages.
- Wikipedia.
- News article paywalls.

PRIORITY COUNTIES + KNOWN SECTIONS (be especially aggressive on these):
- Loudoun §5.05 Data Center Overlay District — look for the 2025 ZOAM final ordinance
  PDF or the loudoun.gov/5608/Data-Center-Standards-Locations page.
- Loudoun §5.06 Lighting + Glare Standards for Data Centers — same path.
- Loudoun Use-Specific Standards Phase 2 (LEX/draft) — search loudoun.gov/datacenters
  for the latest draft PDF or Legistar agenda item.
- Prince William DCOZO §32-300.41 — search municode for the DCOZO overlay section.
- Prince William Digital Gateway CPA — pwcva.gov has a dedicated CPA page.
- Fairfax Use-Specific Standards for Data Centers, Zoning Ordinance Article 4 Part 1
  — fairfax publishes zoning code at online.encodeplus.com OR fairfaxcounty.gov
  ZOA-2024-something. Find the specific 4-101.7 (Data Centers) page.

Output a SINGLE JSON object inside a ```json fence with this schema:

```json
{
  "direct_url": "<the best direct URL you found>",
  "url_type": "municode | ecode360 | pdf | county_page | state_lis | legistar | other",
  "confidence": "high | medium | low",
  "rationale": "<one sentence: why this URL is the best direct link>",
  "search_queries_used": ["<query 1>", "<query 2>", "..."]
}
```

If after exhaustive search you genuinely cannot find a section anchor:
- Prefer a PDF of the full code (better than a department homepage).
- Prefer the specific ZTA/ZOAM amendment page (better than a department homepage).
- Last resort: any non-landing-page on the county website that mentions the
  specific ordinance.
- NEVER fall back to the bare department homepage — that defeats the purpose.

Output ONLY the fenced JSON. No prose outside the fence.
"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _entry_cache_key(county: str, kind: str, entry: dict) -> str:
    """Stable hash key for an ordinance entry so reruns hit cache."""
    blob = json.dumps({
        "county": county,
        "kind": kind,
        "name": (entry.get("name") or "").strip(),
        "section": (entry.get("section") or entry.get("stage") or "").strip(),
        "original_link": (entry.get("link") or "").strip(),
    }, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _is_landing_page(url: str) -> bool:
    """Heuristic: True if the URL looks like a department landing page."""
    if not url:
        return True
    if any(p.match(url) for p in LANDING_PAGE_PATTERNS):
        return True
    # Specific known landing pages
    landing_known = {
        "https://www.loudoun.gov/Zoning",
        "https://www.loudoun.gov/2862/Zoning",
        "https://www.loudoun.gov/datacenters",
        "https://www.pwcva.gov/department/planning-office",
        "https://www.pwcva.gov/department/planning-office/zoning-text-amendments",
        "https://www.pwcva.gov/department/planning-office/pw-digital-gateway",
        "https://www.fairfaxcounty.gov/planning-development/zoning",
        "https://www.fairfaxcounty.gov/planning-development/fairfax-county-comprehensive-plan",
        "https://henrico.us/planning",
        "https://henrico.gov/planning/",
        "https://staffordcountyva.gov/planning",
        "https://www.staffordcountyva.gov/government/departments_p-z/planning_and_zoning/index.php",
        "https://www.spotsylvania.va.us/690/Planning-Zoning",
        "https://co.caroline.va.us/270/Zoning-Ordinance",
        "https://www.mecklenburgva.com/348/Planning-Commission",
        "https://www.kinggeorgecountyva.gov/506/Planning-Zoning",
        "https://orangecountyva.gov/784/Planning-and-Zoning",
        "https://library.municode.com/va/fauquier_county/codes/code_of_ordinances",
        "https://library.municode.com/va/albemarle_county/codes/code_of_ordinances",
        "https://library.municode.com/va/greene_county/codes/code_of_ordinances",
        "https://library.municode.com/va/goochland_county/codes/code_of_ordinances",
        "https://library.municode.com/va/charles_city_county/codes/code_of_ordinances",
        "https://library.municode.com/va/powhatan_county/codes/code_of_ordinances",
        "https://ecode360.com/FR2989",
    }
    return url.rstrip("/") in {u.rstrip("/") for u in landing_known}


def _extract_json_block(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    m = re.search(r"```json\s*(.+?)\s*```", text, re.DOTALL)
    raw = m.group(1) if m else text
    raw = raw.strip()
    if raw.lower().startswith("json\n"):
        raw = raw[5:]
    candidates = [raw]
    m2 = re.search(r"\{.*\}", raw, re.DOTALL)
    if m2:
        candidates.append(m2.group(0))
    for c in candidates:
        try:
            return json.loads(c)
        except json.JSONDecodeError:
            continue
    return None


def _extract_citations(resp) -> list[dict]:
    citations: list[dict] = []
    try:
        cands = resp.candidates or []
        gm = cands[0].grounding_metadata if cands else None
        if gm and getattr(gm, "grounding_chunks", None):
            for ch in gm.grounding_chunks:
                web = getattr(ch, "web", None)
                if web:
                    citations.append({
                        "title": getattr(web, "title", None),
                        "uri": getattr(web, "uri", None),
                    })
    except Exception as e:
        log.debug("Citation extract: %s", e)
    return citations


def _validate_url(url: str, timeout: float = 12.0) -> dict[str, Any]:
    """HEAD then GET (some hosts 405 HEAD). Return dict with status + verified flag."""
    if not url or not url.startswith("http"):
        return {"verified": False, "status_code": None, "browser_verified": False,
                "error": "invalid url"}

    host = urlparse(url).netloc.lower()
    headers = {
        "User-Agent": CHROME_UA,
        "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "application/pdf,*/*;q=0.8"),
        "Accept-Language": "en-US,en;q=0.9",
    }

    # Try GET (safer than HEAD for many CDN/PDF hosts), follow redirects
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as cx:
            r = cx.get(url)
            sc = r.status_code
            if 200 <= sc < 400:
                return {"verified": True, "status_code": sc, "browser_verified": False,
                        "error": None, "final_url": str(r.url)}
            if sc == 403 and any(host.endswith(h) for h in ANTI_BOT_HOSTS):
                return {"verified": False, "status_code": sc, "browser_verified": True,
                        "error": "anti-bot 403, flagged for browser verification",
                        "final_url": str(r.url)}
            return {"verified": False, "status_code": sc, "browser_verified": False,
                    "error": f"http {sc}", "final_url": str(r.url)}
    except httpx.HTTPError as e:
        # Some HEAD timeouts on PDF hosts; treat as anti-bot flag
        if any(h in host for h in ANTI_BOT_HOSTS):
            return {"verified": False, "status_code": None, "browser_verified": True,
                    "error": f"network error on anti-bot host: {type(e).__name__}"}
        return {"verified": False, "status_code": None, "browser_verified": False,
                "error": f"{type(e).__name__}: {str(e)[:100]}"}


# ---------------------------------------------------------------------------
# Gemini call
# ---------------------------------------------------------------------------
def get_client():
    load_dotenv(BACKEND_DIR / ".env")
    from google import genai
    return genai.Client(
        vertexai=True,
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_REGION", "us-east5"),
    )


def find_direct_url(client, county: str, entry: dict, kind: str) -> dict[str, Any]:
    """Single Gemini call: find the direct ordinance section URL.

    Args:
        client: genai.Client instance
        county: e.g. "Loudoun"
        entry: ordinance entry dict
        kind: "existing" or "in_progress"
    Returns:
        dict w/ keys: direct_url, url_type, confidence, rationale,
        search_queries_used, _citations, _raw_text
    """
    from google.genai import types

    name = entry.get("name") or "(unnamed)"
    section = entry.get("section") or entry.get("stage") or ""
    current_link = entry.get("link") or ""

    # Build targeted search query suggestions based on the section format
    section_clean = section.replace("§", "§").strip()

    prompt = (
        f"County: {county} County, Virginia.\n"
        f"Ordinance kind: {kind}.\n"
        f"Ordinance name: {name}\n"
        f"Section / stage: {section_clean}\n"
        f"Current placeholder URL (usually a landing page — REPLACE this): {current_link}\n\n"
        f"Task: Find the SINGLE BEST DIRECT URL to the actual text of this "
        f"ordinance section. Use google_search at least 3 times. Suggested queries:\n"
        f"  - \"{county}\" \"{section_clean}\" data center ordinance\n"
        f"  - \"{county}\" zoning \"{section_clean}\"\n"
        f"  - \"{county} County\" \"{name}\" municode\n"
        f"  - site:library.municode.com \"{county}\" \"{section_clean}\"\n"
        f"  - site:ecode360.com {county}\n"
        f"  - \"{county}\" \"{name}\" PDF\n\n"
        f"Return the ```json fenced JSON object per the system prompt schema.\n"
        f"Remember: NEVER return the bare zoning department landing page — "
        f"if you can't find a section anchor, return the specific ZTA/ZOAM "
        f"page or the full code PDF, not the department homepage."
    )
    resp = client.models.generate_content(
        model="gemini-2.5-pro",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=LINK_FINDER_SYS_PROMPT,
            tools=[types.Tool(google_search=types.GoogleSearch())],
            max_output_tokens=2048,
        ),
    )
    text = resp.text or ""
    parsed = _extract_json_block(text) or {
        "direct_url": "", "url_type": "other", "confidence": "low",
        "rationale": "agent_parse_failed",
        "search_queries_used": [],
    }
    parsed["_raw_text"] = text
    parsed["_citations"] = _extract_citations(resp)
    return parsed


def find_direct_url_retry(client, county: str, entry: dict, kind: str,
                          prior_failed_urls: list[str],
                          prior_reasons: list[str]) -> dict[str, Any]:
    """Retry Gemini after a failed first attempt. Pass in the failed URLs as
    negative examples so the model doesn't propose them again."""
    from google.genai import types

    name = entry.get("name") or "(unnamed)"
    section = entry.get("section") or entry.get("stage") or ""
    current_link = entry.get("link") or ""

    section_clean = section.replace("§", "§").strip()

    failed_list = "\n".join(f"  - {u}  (reason: {r})"
                            for u, r in zip(prior_failed_urls, prior_reasons))

    prompt = (
        f"County: {county} County, Virginia.\n"
        f"Ordinance kind: {kind}.\n"
        f"Ordinance name: {name}\n"
        f"Section / stage: {section_clean}\n"
        f"Current placeholder URL: {current_link}\n\n"
        f"YOU ALREADY TRIED THESE URLS AND THEY FAILED:\n"
        f"{failed_list}\n\n"
        f"Do NOT propose any of those URLs again. Use google_search 4-6 more "
        f"times with DIFFERENT queries. Strategies to try:\n"
        f"  1. Open library.municode.com and find the actual nodeId for the "
        f"specific section in {county} County's code. The URL format is "
        f"library.municode.com/va/{county.lower().replace(' ', '_')}_county/codes/code_of_ordinances?nodeId=ARTX_S###\n"
        f"  2. Search for the PDF of {county} County's complete zoning code "
        f"on county.gov — try filetype:pdf in the query.\n"
        f"  3. Look for the actual Board of Supervisors meeting minutes / "
        f"Legistar file / agenda packet that adopted this ordinance and "
        f"link to that.\n"
        f"  4. For Loudoun specifically: try https://www.loudoun.gov/zoningordinance "
        f"or https://www.loudoun.gov/datacenters or the Phase 1 ZOAM PDF.\n"
        f"  5. Try ecode360.com/{{slug}} for the county.\n\n"
        f"Return the ```json fenced JSON. Be aggressive — DO NOT return the "
        f"bare department homepage as a fallback. Anything other than the "
        f"department homepage is better."
    )
    resp = client.models.generate_content(
        model="gemini-2.5-pro",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=LINK_FINDER_SYS_PROMPT,
            tools=[types.Tool(google_search=types.GoogleSearch())],
            max_output_tokens=2048,
        ),
    )
    text = resp.text or ""
    parsed = _extract_json_block(text) or {
        "direct_url": "", "url_type": "other", "confidence": "low",
        "rationale": "agent_parse_failed",
        "search_queries_used": [],
    }
    parsed["_raw_text"] = text
    parsed["_citations"] = _extract_citations(resp)
    return parsed


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
def _load_cache() -> dict[str, Any]:
    if RESOLUTION_LOG_PATH.exists():
        try:
            with open(RESOLUTION_LOG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            log.warning("Cache file corrupt; starting fresh")
    return {"resolutions": {}, "meta": {}}


def _save_cache(cache: dict) -> None:
    with open(RESOLUTION_LOG_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Main resolver
# ---------------------------------------------------------------------------
def _eval_proposal(direct: str, current: str,
                   validation: dict) -> tuple[bool, str]:
    """Decide whether to accept a proposed URL. Returns (accepted, reason)."""
    if not direct:
        return False, "no_url_proposed"
    if _is_landing_page(direct):
        return False, "proposed_url_is_landing_page"
    if direct.rstrip("/") == (current or "").rstrip("/"):
        return False, "proposed_url_same_as_current"
    if validation.get("verified"):
        return True, "verified"
    if validation.get("browser_verified"):
        return True, "browser_verified_anti_bot"
    return False, f"validation_failed: {validation.get('error')}"


def resolve_entry(client, county: str, kind: str, entry: dict, cache: dict,
                  force: bool = False, max_retries: int = 2) -> dict[str, Any]:
    """Resolve one ordinance entry. Returns a resolution dict. Updates cache.

    If the first Gemini call returns a URL that fails validation or is a
    landing page, retry up to `max_retries` times with the failed URLs as
    negative examples."""
    key = _entry_cache_key(county, kind, entry)
    if not force and key in cache.get("resolutions", {}):
        cached = cache["resolutions"][key]
        log.info("  CACHE HIT [%s] %s | %s", county, kind, entry.get("name", "")[:40])
        return cached

    name = entry.get("name") or "(unnamed)"
    current = entry.get("link") or ""

    log.info("Resolving: [%s] %s | %s | current=%s",
             county, kind, name[:48], current[:60])

    attempts: list[dict] = []
    final_direct = ""
    final_validation: dict = {"verified": False, "status_code": None,
                              "browser_verified": False, "error": "no url returned"}
    final_url_type = "other"
    final_confidence = "low"
    final_rationale = ""
    final_citations: list[dict] = []
    final_queries: list[str] = []
    failed_urls: list[str] = []
    failed_reasons: list[str] = []
    accepted = False
    decision_reason = ""

    for attempt_idx in range(max_retries + 1):
        try:
            if attempt_idx == 0:
                result = find_direct_url(client, county, entry, kind)
            else:
                result = find_direct_url_retry(client, county, entry, kind,
                                               failed_urls, failed_reasons)
        except Exception as e:
            log.warning("  Gemini call failed (attempt %d): %s",
                        attempt_idx + 1, str(e)[:200])
            result = {
                "direct_url": "", "url_type": "other", "confidence": "low",
                "rationale": f"gemini_error: {type(e).__name__}",
                "search_queries_used": [],
                "_citations": [], "_raw_text": "",
            }

        direct = (result.get("direct_url") or "").strip()
        attempt_tag = "first" if attempt_idx == 0 else f"retry_{attempt_idx}"
        log.info("  Gemini proposed (%s): %s (%s, %s)",
                 attempt_tag, direct[:90],
                 result.get("url_type"), result.get("confidence"))

        validation = {"verified": False, "status_code": None,
                      "browser_verified": False, "error": "no url returned"}
        if direct and direct.startswith("http"):
            validation = _validate_url(direct)
            log.info("  Validation: status=%s verified=%s browser_verified=%s",
                     validation.get("status_code"), validation.get("verified"),
                     validation.get("browser_verified"))

        attempts.append({
            "attempt": attempt_idx + 1,
            "tag": attempt_tag,
            "proposed_url": direct,
            "url_type": result.get("url_type"),
            "confidence": result.get("confidence"),
            "rationale": result.get("rationale"),
            "validation": validation,
        })

        accepted, decision_reason = _eval_proposal(direct, current, validation)

        # On success, record final state and break
        if accepted:
            final_direct = direct
            final_validation = validation
            final_url_type = result.get("url_type") or "other"
            final_confidence = result.get("confidence") or "low"
            final_rationale = result.get("rationale") or ""
            final_citations = result.get("_citations", [])
            final_queries = result.get("search_queries_used", [])
            break

        # Otherwise, record the failure and prepare retry
        if direct:
            failed_urls.append(direct)
            failed_reasons.append(decision_reason)

        # Track most-recent attempt as the final (in case all retries fail)
        final_direct = direct
        final_validation = validation
        final_url_type = result.get("url_type") or "other"
        final_confidence = result.get("confidence") or "low"
        final_rationale = result.get("rationale") or ""
        final_citations = result.get("_citations", [])
        final_queries = result.get("search_queries_used", [])

        # Small pause between retries
        if attempt_idx < max_retries:
            time.sleep(0.5)

    final_url = final_direct if accepted else current

    resolution = {
        "county": county,
        "kind": kind,
        "entry_name": name,
        "entry_section": entry.get("section") or entry.get("stage") or "",
        "old_link": current,
        "proposed_url": final_direct,
        "url_type": final_url_type,
        "confidence": final_confidence,
        "rationale": final_rationale,
        "validation": final_validation,
        "accepted": accepted,
        "final_url": final_url,
        "decision_reason": decision_reason,
        "attempts": attempts,
        "gemini_citations": final_citations,
        "search_queries_used": final_queries,
        "resolved_at": datetime.now(timezone.utc).isoformat(),
    }
    cache.setdefault("resolutions", {})[key] = resolution
    _save_cache(cache)
    return resolution


# ---------------------------------------------------------------------------
# Apply resolutions to county_data.json
# ---------------------------------------------------------------------------
def apply_resolutions(resolutions_by_county: dict[str, list[dict]]) -> None:
    """Write the final_url into county_data.json for each accepted resolution.
    Preserve old URL in `_landing_page` field. Add `_verification` field with
    validation details."""
    with open(COUNTY_DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    updated_count = 0
    for county_name, county_resolutions in resolutions_by_county.items():
        county = data["counties"].get(county_name)
        if not county:
            log.warning("Skipping apply for %s — not in county_data", county_name)
            continue
        ords = county.setdefault("ordinances", {})

        for res in county_resolutions:
            if not res.get("accepted"):
                continue
            kind = res["kind"]
            target_name = res["entry_name"]
            target_section = res["entry_section"]
            ord_list = ords.get(kind, []) or []
            for entry in ord_list:
                entry_name = entry.get("name") or ""
                entry_section = entry.get("section") or entry.get("stage") or ""
                if entry_name == target_name and entry_section == target_section:
                    old = entry.get("link", "")
                    new = res["final_url"]
                    if old != new:
                        # Only set _landing_page if not already set (preserves
                        # the very first replacement's old URL across re-runs)
                        if "_landing_page" not in entry and old:
                            entry["_landing_page"] = old
                        entry["link"] = new
                        entry["_verification"] = {
                            "url_type": res.get("url_type"),
                            "confidence": res.get("confidence"),
                            "verified": res["validation"].get("verified"),
                            "status_code": res["validation"].get("status_code"),
                            "browser_verified": res["validation"].get("browser_verified", False),
                            "resolved_at": res.get("resolved_at"),
                        }
                        updated_count += 1
                    break

    # Bump _meta
    data.setdefault("_meta", {})
    data["_meta"]["last_direct_link_run"] = datetime.now(timezone.utc).isoformat()
    data["_meta"]["direct_link_model"] = "gemini-2.5-pro + google_search"

    with open(COUNTY_DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    log.info("Wrote %d link updates to county_data.json", updated_count)


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------
def iter_entries(data: dict, county_filter: list[str] | None = None):
    """Yield (county_name, kind, entry) tuples for every ordinance entry."""
    for county_name, info in data["counties"].items():
        if county_filter and county_name not in county_filter:
            continue
        ords = info.get("ordinances") or {}
        for entry in (ords.get("existing") or []):
            yield county_name, "existing", entry
        for entry in (ords.get("in_progress") or []):
            yield county_name, "in_progress", entry


def run(counties: list[str] | None = None, *, force: bool = False,
        priority_first: bool = True) -> dict[str, Any]:
    """Main entrypoint. Returns summary report."""
    client = get_client()
    cache = _load_cache()

    with open(COUNTY_DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Build ordered task list (priority counties first)
    priority = ["Loudoun", "Prince William", "Fairfax", "Henrico", "Stafford"]
    all_entries = list(iter_entries(data, county_filter=counties))

    if priority_first:
        priority_set = set(priority)
        # Stable sort: priority first
        all_entries.sort(key=lambda t: (
            priority.index(t[0]) if t[0] in priority_set else len(priority) + 1,
            t[0], t[1]
        ))

    log.info("Total ordinance entries to resolve: %d", len(all_entries))

    resolutions_by_county: dict[str, list[dict]] = {}
    stats = {"total": 0, "cache_hits": 0, "gemini_calls": 0,
             "accepted": 0, "rejected": 0,
             "verified_http": 0, "browser_verified": 0}

    for i, (county_name, kind, entry) in enumerate(all_entries, start=1):
        stats["total"] += 1
        key = _entry_cache_key(county_name, kind, entry)
        was_cached = (key in cache.get("resolutions", {})) and not force
        if was_cached:
            stats["cache_hits"] += 1
        else:
            stats["gemini_calls"] += 1

        log.info("[%d/%d] %s | %s | %s",
                 i, len(all_entries), county_name, kind,
                 (entry.get("name") or "")[:50])
        try:
            res = resolve_entry(client, county_name, kind, entry, cache, force=force)
        except Exception as e:
            log.error("  resolve_entry FAILED: %s", str(e)[:200])
            continue

        resolutions_by_county.setdefault(county_name, []).append(res)
        if res.get("accepted"):
            stats["accepted"] += 1
            v = res.get("validation", {}) or {}
            if v.get("verified"):
                stats["verified_http"] += 1
            elif v.get("browser_verified"):
                stats["browser_verified"] += 1
        else:
            stats["rejected"] += 1

        # Small pacing between Gemini calls to avoid burst-rate
        if not was_cached:
            time.sleep(0.5)

    # Apply resolutions to county_data.json
    apply_resolutions(resolutions_by_county)

    # Update cache meta
    cache.setdefault("meta", {})
    cache["meta"]["last_run"] = datetime.now(timezone.utc).isoformat()
    cache["meta"]["last_run_stats"] = stats
    _save_cache(cache)

    log.info("=" * 60)
    log.info("FINAL STATS: %s", stats)
    return {"stats": stats, "by_county": {c: len(rs) for c, rs in resolutions_by_county.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--county", action="append",
                        help="Run only the named county (repeatable). Default: all.")
    parser.add_argument("--force", action="store_true",
                        help="Ignore cache and re-resolve every entry.")
    parser.add_argument("--no-priority", action="store_true",
                        help="Don't sort priority counties first.")
    args = parser.parse_args()
    rep = run(counties=args.county, force=args.force,
              priority_first=not args.no_priority)
    print("\n" + "=" * 60)
    print("DIRECT-LINK RESOLVER FINAL REPORT")
    print("=" * 60)
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
