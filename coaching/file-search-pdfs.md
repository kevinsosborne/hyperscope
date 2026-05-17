# Gemini File Search corpus — 15 seed PDFs to download

Save each to `backend/data/seed_pdfs/<filename>` (exact filenames in
`services/file_search_setup.py`).

Run after billing is enabled:
```powershell
cd backend
.venv\Scripts\Activate.ps1
python -m services.file_search_setup
```

Setup will create the store + upload + index every PDF that's present in
`data/seed_pdfs/`. Missing files are skipped (you can add them later).

## Priority 1 — must-have (5 PDFs)

| Display name | Filename | Source URL |
|---|---|---|
| JLARC 2024 Data Center Report | `jlarc-2024-data-centers.pdf` | https://jlarc.virginia.gov/landing-2024-data-centers.asp |
| Loudoun §5.05 Data Center Performance Standards | `loudoun-data-center-standards.pdf` | https://www.loudoun.gov/DocumentCenter/View/3084/Article-5_Use-Standards-PDF |
| PWC Data Center Opportunity Zone Overlay (DCOZO) | `pwc-dcozo.pdf` | https://www.pwcva.gov/department/planning/data-center-opportunity-zone-overlay |
| Fairfax 2024 DC Zoning Amendment | `fairfax-dc-zoning-2024.pdf` | https://www.fairfaxcounty.gov/planning-development/data-centers |
| Dominion Energy 2024 IRP (executive summary) | `dominion-2024-irp.pdf` | https://www.dominionenergy.com/about-us/making-energy/integrated-resource-plan |

## Priority 2 — strong-have (5 PDFs)

| Display name | Filename | Source URL |
|---|---|---|
| Fauquier Comprehensive Plan | `fauquier-comp-plan.pdf` | https://www.fauquiercounty.gov/government/departments-h-z/planning-zoning/comprehensive-plan |
| Spotsylvania DC Zoning Provisions | `spotsylvania-dc-zoning.pdf` | County GIS portal |
| EPA ENERGY STAR DC Best Practices | `epa-energystar-dc.pdf` | https://www.energystar.gov/buildings/tools-and-resources/data-center-energy-efficiency |
| DOE DC Load Growth + Grid Integration | `doe-dc-load-growth.pdf` | https://www.energy.gov/oe/articles/data-center-load-growth-and-grid-integration |
| Uptime Institute Global Survey | `uptime-global-survey.pdf` | https://uptimeinstitute.com/resources/research-and-reports/ |

## Priority 3 — nice-to-have (5 PDFs)

| Display name | Filename | Source URL |
|---|---|---|
| SCC Order PUR-2024-00059 (Wishing Star) | `scc-pur-2024-00059.pdf` | https://scc.virginia.gov/pages/Docket-Search |
| SCC Order PUR-2023-00153 (Manassas) | `scc-pur-2023-00153.pdf` | Same SCC portal |
| VA Code § 15.2-2316.6 (2024 Disclosure Law) | `va-code-15-2-2316-6.pdf` | https://lis.virginia.gov/cgi-bin/legp604.exe?ses=241&typ=bil&val=hb1601 |
| Caroline County Comp Plan | `caroline-comp-plan.pdf` | County GIS portal |
| Stafford Industrial Zoning | `stafford-industrial-zoning.pdf` | https://gis.staffordcountyva.gov/ |

## Easy download script (run once Tier 1 is enabled)

```powershell
cd "C:\Users\kosbo\OneDrive\Documents\Claude\Google Hackathon\hyperscope\backend\data\seed_pdfs"

# Priority 1 only (must-haves)
Invoke-WebRequest -Uri "https://jlarc.virginia.gov/pdfs/reports/Rpt570.pdf" -OutFile "jlarc-2024-data-centers.pdf"
Invoke-WebRequest -Uri "https://www.loudoun.gov/DocumentCenter/View/3084" -OutFile "loudoun-data-center-standards.pdf"
# (rest manual via browser; many county portals require click-through)
```

JLARC is the most important — that one document alone gives the
Best-Practices Auditor authoritative state-legislative-oversight citations
that no other source provides.

## Verify upload

After running `python -m services.file_search_setup`:

```powershell
# Confirm store exists + has documents
python -c "
import os
from dotenv import load_dotenv
load_dotenv()
from google import genai
client = genai.Client(api_key=os.getenv('GEMINI_API_KEY'))
for s in client.file_search_stores.list():
    print(f'{s.name}  display=\"{s.display_name}\"')
    docs = list(client.file_search_stores.documents.list(file_search_store=s.name))
    for d in docs[:20]:
        print(f'  - {d.display_name}')
"
```

Then update `.env` with `GEMINI_FILE_SEARCH_STORE=fileSearchStores/...` and
restart backend.
