# Hyperscope deploy — Vercel + Cloud Run

## Architecture

```
Vercel CDN (frontend)
  → Next.js 16 static + serverless functions
  → API calls via NEXT_PUBLIC_BACKEND_URL pointing at Cloud Run
        ↓
Google Cloud Run (backend)
  → FastAPI + SQLite atlas pre-baked in container
  → Endpoints: /atlas /facility /operator /atlas/operators /atlas/query
                /pipeline/run /pipeline/stream /admin/quota
  → SSE streaming supported by Cloud Run gen2 runtime
```

## Pre-deploy checklist

- [ ] Atlas seeded + scores + briefs + wikis ingested locally
- [ ] All env vars confirmed in backend/.env (don't commit!)
- [ ] Frontend builds clean: `cd frontend && npm run build` (no TS errors)
- [ ] Backend smoke: `curl http://127.0.0.1:8000/healthz` → 200
- [ ] Demo facilities + operators load: `curl /facility/82` + `/operator/aws`
- [ ] Mapbox replaced by Google Maps everywhere — no mapbox-gl in package.json

## Step 1: Backend → Cloud Run

```powershell
cd "C:\Users\kosbo\OneDrive\Documents\Claude\Google Hackathon\hyperscope\backend"

# Set your GCP project + region
$env:GCP_PROJECT_ID = "hyperscope-2026"   # replace w/ your real project
$env:GCP_REGION = "us-east1"              # close to Virginia data centers

# Build + push container
gcloud auth configure-docker us-east1-docker.pkg.dev
gcloud builds submit --tag us-east1-docker.pkg.dev/$env:GCP_PROJECT_ID/hyperscope/backend:latest .

# Deploy to Cloud Run (gen2 runtime for SSE streaming)
gcloud run deploy hyperscope-backend `
  --image us-east1-docker.pkg.dev/$env:GCP_PROJECT_ID/hyperscope/backend:latest `
  --region $env:GCP_REGION `
  --execution-environment gen2 `
  --allow-unauthenticated `
  --cpu 1 --memory 512Mi `
  --timeout 600 `
  --set-env-vars "GEMINI_API_KEY=$env:GEMINI_API_KEY,YOUTUBE_DATA_API_KEY=$env:YOUTUBE_DATA_API_KEY,SYNTHESIZER_MODEL=gemini-2.5-flash,RANKER_MODEL=gemini-2.5-flash"
```

Note service URL (e.g. `https://hyperscope-backend-xxxxx-ue.a.run.app`) for the
frontend env var below.

## Step 2: Frontend → Vercel

```powershell
cd "C:\Users\kosbo\OneDrive\Documents\Claude\Google Hackathon\hyperscope\frontend"

# Install CLI (one-time)
npm install -g vercel

# Login (browser opens)
vercel login

# Set env vars BEFORE first deploy
vercel env add NEXT_PUBLIC_GOOGLE_MAPS_KEY production
# paste: YOUR_GOOGLE_MAPS_API_KEY

vercel env add NEXT_PUBLIC_BACKEND_URL production
# paste: https://hyperscope-backend-xxxxx-ue.a.run.app

# Deploy
vercel --prod
```

Vercel will:
- Auto-detect Next.js 16
- Build SSR + static pages
- Deploy to `<project>.vercel.app`
- Output the live URL

## Step 3: Add Vercel domain to Google Maps key allowlist

1. Cloud Console → APIs & Services → Credentials → click your Maps key
2. Under "Website restrictions" → add: `https://*.vercel.app/*`
3. Save (takes <30 sec to propagate)

## Step 4: Update CORS on backend

If Vercel domain isn't `*.vercel.app`, also add to backend CORS:

```python
# backend/main.py
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://hyperscope.vercel.app",
        "https://hyperscope-*.vercel.app",
        "http://localhost:3000",
    ],
    ...
)
```

Currently set to `["*"]` so this is permissive enough out of the box. Tighten
post-demo if going to real production.

## Step 5: Verify end-to-end

```powershell
# Hit the public Vercel URL
curl https://hyperscope.vercel.app

# Should return Next.js HTML w/ Hyperscope title

# Verify backend reachable from Vercel side
curl https://hyperscope.vercel.app/api/health || echo "frontend doesn't proxy backend; that's expected — frontend calls backend directly via NEXT_PUBLIC_BACKEND_URL"

# Verify backend directly
curl https://hyperscope-backend-xxxxx-ue.a.run.app/healthz
curl https://hyperscope-backend-xxxxx-ue.a.run.app/admin/quota
```

Open browser → click marker → side panel opens → click Concerns tab → see real
quotes → click YouTube deep-link → opens at timestamp.

## Costs

| Service | Per-demo cost | Free tier |
|---|---:|---|
| Vercel (frontend) | $0 | Hobby: unlimited bandwidth on hobby tier |
| Cloud Run (backend) | <$0.01 | First 2M requests/mo free |
| Google Maps | $0 | 28k map loads/mo free |
| YouTube Data API | $0 | 10k units/day |
| Gemini Flash | <$0.10 | Caps at free tier limits |

Total: under $1 for the full demo run on $25 GCP credit.

## Rollback / iteration

```powershell
# Quickly redeploy frontend after edit
vercel --prod

# Or roll back to previous deploy
vercel rollback <deployment-url>

# Redeploy backend
gcloud builds submit --tag us-east1-docker.pkg.dev/$env:GCP_PROJECT_ID/hyperscope/backend:latest .
gcloud run deploy hyperscope-backend --image us-east1-docker.pkg.dev/$env:GCP_PROJECT_ID/hyperscope/backend:latest --region $env:GCP_REGION
```

## Demo-day failover

If Cloud Run hits an issue mid-demo:
1. Vercel frontend keeps serving (cached pages still work)
2. Atlas data is bundled in the Cloud Run image — restart fixes most issues
3. Fallback: run backend locally + ngrok tunnel: `ngrok http 8000`
4. Update `NEXT_PUBLIC_BACKEND_URL` on Vercel to ngrok URL, redeploy (~30 sec)
