# Virginia public data sources for Hyperscope enrichment

Free authoritative datasets for atlas enrichment + RAG corpus seeding.

## 🔥 Highest-value adds (do these first)

### 1. JLARC Data Center Report (Dec 2024)
**Authoritative legislative oversight report on VA data center industry impacts.**
- URL: https://jlarc.virginia.gov/landing-2024-data-centers.asp
- Format: PDF (~150 pages) + appendices
- Use: Add to Vertex RAG corpus as the foundational policy reference
- Value: gold-standard citation for Best-Practices Auditor agent — VA's own legislative analysis of data center water, energy, fiscal, and community impacts
- Action: download → upload to `gs://hyperscope-rag-corpus/seed/jlarc-data-centers-2024.pdf`

### 2. Virginia Code § 15.2-2316.6 — Data Center Site Disclosure (2024)
New state law requiring localities to disclose data center site applications.
- Bill text: https://lis.virginia.gov/cgi-bin/legp604.exe?ses=241&typ=bil&val=hb1601
- Use: cite in "Transparency" axis scoring for any facility filed after 7/1/2024

### 3. Dominion Energy 2024 Integrated Resource Plan (IRP)
Documents load growth projections from data centers; Cluster studies.
- URL: https://www.dominionenergy.com/about-us/making-energy/integrated-resource-plan
- Use: Suitability agent input — does the area have transmission headroom?

### 4. Virginia State Corporation Commission (SCC) Docket Search
All utility regulatory filings; data center load testimony.
- URL: https://scc.virginia.gov/pages/Docket-Search
- Format: search by case # (e.g., PUR-2024-00059 = Dominion CPCN for new substation)
- Use: link from facility detail page → "regulatory filings" panel
- API: no public API; HTML scrape via `tool_http_request`

### 5. Virginia DEQ Environmental Permit Database (EPS)
Air permits, NPDES water discharge permits, stormwater, hazardous waste.
- URL: https://apps.deq.virginia.gov/PermittingHub
- Format: searchable web UI per facility
- Use: facility detail page → "environmental permits" tab → list of active permits + last inspection date

## County-level GIS portals (parcel data, zoning, CUPs)

| County | Portal | Format |
|---|---|---|
| Loudoun | https://logis.loudoun.gov/Html5Viewer/ | ArcGIS REST |
| Prince William | https://gisweb.pwcgov.org/ | ArcGIS REST |
| Fairfax | https://www.fairfaxcounty.gov/maps/ | ArcGIS REST |
| Fauquier | https://www.fauquiercounty.gov/government/departments-h-z/it-services/gis | ArcGIS REST |
| Spotsylvania | https://www.spotsylvania.va.us/gis | web UI |
| Stafford | https://gis.staffordcountyva.gov/ | ArcGIS REST |
| Henrico | https://henrico.us/services/online-data-mapping/ | ArcGIS REST |
| Mecklenburg | https://www.mecklenburgcountyva.gov/ | web UI |

All ArcGIS REST endpoints support GeoJSON queries: parcel ID, owner, zoning class, acreage, sale date, assessed value.

## Federal / regional datasets

### EIA Open Data — Form 861 (utility annual)
- URL: https://www.eia.gov/electricity/data/eia861/
- Use: serving utility load growth, capacity additions

### HIFLD (Homeland Infrastructure Foundation-Level Data)
- URL: https://hifld-geoplatform.opendata.arcgis.com/
- Datasets: electric substations, transmission lines, water utilities
- Use: Suitability agent — nearest substation distance, transmission proximity
- Format: GeoJSON / ArcGIS REST

### EPA eGRID (annual)
- URL: https://www.epa.gov/egrid
- Use: serving utility fuel mix → Best-Practices "energy mix disclosure" axis

### FERC Form 715 — Transmission Plans
- URL: https://www.ferc.gov/electric-transmission/form-no-715
- Use: long-term transmission constraints

### PJM Interconnection Queue (RTO)
- URL: https://www.pjm.com/planning/services-requests/interconnection-queues
- Format: monthly XLS
- Use: track new data center load additions in PJM territory

## County BOS / Planning Commission video archives

These are the source for the Concern Researcher agent:

| County | YouTube Channel | Granicus |
|---|---|---|
| Loudoun | UC76aN9wPzr0wuENd0_GSGOg | https://loudoun.granicus.com/ViewPublisher.php?view_id=68 |
| Prince William | UCa1n2J95uEZ_pmDOuLg5XRA | https://pwc.granicus.com/ViewPublisher.php?view_id=1 |
| Fairfax | UCxNcYI5wzVUFNTfQuOWzPpQ | https://fairfax.granicus.com/ViewPublisher.php?view_id=1 |
| Fauquier | UCJBnUUWfsK2sR3GhwoYrgUw | https://fauquier.granicus.com/ |
| Stafford | UCD2EFK3sJ9PWGv7q3MIBlPg | https://stafford.granicus.com/ |
| Mecklenburg | varies | n/a |

## Recommended additions to Vertex RAG corpus

Beyond the 6 originally seeded:
1. JLARC Data Center Report (2024) — **mandatory**
2. Virginia Code § 15.2-2316.6 (2024 disclosure law)
3. Dominion 2024 IRP (executive summary at minimum, full report if it fits)
4. Loudoun County Data Center Performance Standards (already seeded)
5. PWC DCOZO (already seeded)
6. Uptime Institute 2025 Public Report
7. EPA ENERGY STAR DC Best Practices
8. DOE Office of Electricity DC Load Growth Guidance
9. VA SCC Final Order Case No. PUR-2024-00059 (Wishing Star substation CPCN)
10. Fauquier Comp Plan amendments re: data centers (2023+)

Total: 10 docs, ~2,000 pages — well within Vertex RAG free tier.

## Implementation priority

**Day 1 evening if time** (after keys land):
- [ ] Download JLARC report → upload to GCS bucket
- [ ] Add VA SCC docket link per facility to atlas (column: `scc_docket_urls JSON`)

**Day 2 morning**:
- [ ] Wire `tool_http_request` to VA SCC search in atlas_chat pipeline so the chat agent can pull live docket links
- [ ] Add "Regulatory Filings" tab to FacilityPanel showing linked SCC + DEQ permit references

**Day 2 stretch**:
- [ ] HIFLD substation overlay on map (toggle on/off)
- [ ] PJM queue XLS ingest → "Coming Soon" markers on map (planned facilities)
