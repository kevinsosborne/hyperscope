# How Hyperscope Scores Your County's Data-Center Ordinance

**A 1-page citizen explainer.** Last updated 2026-05-16.

When a data center the size of a Walmart wants to go up near your house, the rules that decide what your county can require — noise limits, setbacks, water disclosure, backup-generator pollution controls, decommissioning bonds — live inside your county's **zoning ordinance**. Hyperscope reads each Virginia county's ordinance and scores it on a transparent 10-axis rubric so you can see, at a glance, **how strongly the rules protect residents and the public interest.**

We didn't invent the rubric. Every criterion comes from one of three primary sources:

- **Sierra Club Virginia — Local Guidelines for Data Centers** ([sierraclub.org/virginia/local-guidelines-data-centers](https://www.sierraclub.org/virginia/local-guidelines-data-centers)) and the *Unconstrained Demand* policy report
- **Loudoun County Supervisor Mike Turner's White Paper** distributed by VACo (the Virginia Association of Counties), Oct 20 2025
- **JLARC's December 2024 Data Centers in Virginia study** — the Virginia legislature's official review

If a county pushes back on a score, every criterion can be traced to one of these sources — quoted verbatim in `proactiveness_rubric.json`.

## The 10 axes (weights sum to 100)

| # | Axis | Wt | What scoring 5 looks like | What scoring 1 looks like |
|---|---|---:|---|---|
| 1 | **Discretionary Review** (no by-right) | 15 | Every new data center AND substation must get a Special Use Permit with a noticed public hearing | Data centers can be built without any public hearing |
| 2 | **Noise Limits + Verification** | 12 | Hard dBA limit at property line (55 dBA per VACo/Loudoun), covers low-frequency hum, pre- AND post-construction studies, fines for exceedance | Ordinance silent on noise |
| 3 | **Setbacks + Buffers** | 12 | ≥1,000 ft from residential, ≥1 mile for substations, mature-tree buffer required | Buildings can sit at the property line |
| 4 | **Water Disclosure + Protection** | 11 | Pre-approval water-impact + hydrogeologic studies (public), per-MW water cap, drought-priority clause, quarterly public reporting | Water not addressed |
| 5 | **Backup-Generator Emissions** | 10 | Tier IV (or battery/fuel cell) required, generator setback ≥500 ft, fuel-delivery routes + hours restricted, cumulative-impact disclosure | Generators not addressed |
| 6 | **Transparency + Reporting** | 11 | Pre-application community meeting, mailing radius ≥1,000 ft, applicant discloses MW + gallons/day + generator count + parent company, annual public operating report | Administrative approval, statutory-minimum notice only |
| 7 | **Energy Efficiency + Renewable** | 9 | PUE ≤ 1.2 binding, LEED Gold required, ≥50% renewable PPA, waste-heat reuse evaluated, microgrid-ready site design | No efficiency standard |
| 8 | **Ratepayer Protection** | 9 | Written utility commitment that residential ratepayers won't subsidize project-dedicated infrastructure; SCC GS-5 Large-User Rate Class compliance | Ordinance silent on cost allocation |
| 9 | **Cumulative-Impact Study** | 6 | Countywide build-out study (energy, water, air, traffic) required once threshold crossed; periodically updated | Project-by-project review only |
| 10 | **Decommissioning Plan + Bond** | 5 | Plan + posted bond/LOC indexed to inflation, 24-month-vacancy trigger | No decommissioning provision |

## How the composite is computed

Each axis is scored 1–5 by Gemini 2.5 Pro reading the ordinance against the rubric. The composite is `sum( (score/5) × weight )`, producing a 0–100 score. Letter grades follow the standard scale (A ≥ 90, B ≥ 75, C ≥ 60, D ≥ 40, F < 40).

We mark every score as **"verified," "likely," or "silent"** based on what the ordinance text actually says. A score of 1 means "ordinance is silent on this topic" — not "ordinance bans this." The distinction matters because counties may have proffer practices that work informally; the rubric measures what's **codified** because only codified rules survive a change in supervisors or staff.

## Which sources back which axis

| Axis | Primary source | Quote |
|---|---|---|
| Discretionary Review | Sierra Club + VACo/Loudoun + Sierra Unconstrained | "Never allow 'by right' data center development; require local jurisdiction approval." (VACo/Loudoun) |
| Noise | VACo/Loudoun + Sierra Club | "Max of 55 Db at the sending property line. Conduct a pre- and post-construction professional noise study. Include both perceived noise and low frequency noise." (VACo/Loudoun) |
| Setbacks | Sierra Club + VACo/Loudoun | "Buffers of at least 500 feet should be required." (Sierra Local) / "1,000' preferred." (VACo/Loudoun) |
| Water | Sierra Club + Sierra Unconstrained + JLARC | "Water impact studies should be performed before CP/CPA and RZ approvals and made public." (Sierra Local) |
| Backup Generators | Sierra Club + VACo/Loudoun + Sierra Unconstrained | "Require Tier IV backup generators." (VACo/Loudoun) / "8,910 generators have been approved for Virginia data centers, with nearly all of them being cheap, highly polluting Tier 2 models." (Sierra Unconstrained) |
| Transparency | Sierra Unconstrained + JLARC | "Require transparency at the local level: a baseline set of information that is publicly available on energy use, water consumption, diesel generator emissions and total emissions." (Sierra Unconstrained) |
| Energy Efficiency | Sierra Club + VACo/Loudoun | "A data center should achieve a Power Usage Effectiveness (PUE) of 1.1 or lower." (Sierra Local) |
| Ratepayer | Sierra Unconstrained + SCC PUR-2024-00046 | "Data centers must pay the cost of additional infrastructure required so that residential customers are not left holding the bag." (Sierra Unconstrained) |
| Cumulative Impact | Sierra Unconstrained + JLARC + VACo/Loudoun | "Pause approvals on new data centers...until the county can (a) adequately analyze and manage cumulative impacts." (Sierra/PWC Sustainability Commission) |
| Decommissioning | Sierra Club + Sierra Unconstrained | "Data centers have no decommissioning requirements and will live on as a giant hulk of concrete." (Sierra Unconstrained) |

## What to do with your county's score

- **Find your county on the Hyperscope dashboard.** The score is broken down by axis so you can see exactly where the gaps are.
- **Read the "suggested fix" for each axis below 4.** Each one is phrased as a single sentence you could quote at the next Board of Supervisors public-comment period.
- **Bring this rubric to your supervisor.** Every criterion is sourced to Sierra Club / VACo / JLARC — not Hyperscope's opinion. That makes it harder to dismiss.

This rubric is version 1.0. We expect to refine it as Virginia counties update their ordinances during 2026 (Loudoun Phase 2, Prince William DCOZO revisions, Fauquier ongoing). The methodology is open and auditable — see `proactiveness_rubric.json` for every source citation behind every criterion.
