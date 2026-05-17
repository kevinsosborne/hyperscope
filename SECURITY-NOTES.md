# Security notes — public repo hygiene

This repo is the **public, GitHub-ready** version of Hyperscope. It is a scrubbed clone of the original dev workspace. No live API keys, service-account credentials, or private project identifiers are present.

## What was scrubbed

| Secret class | How handled |
|---|---|
| `GEMINI_API_KEY` | Replaced with `YOUR_GEMINI_API_KEY` in all `.env`, docs, and deploy snippets. |
| `YOUTUBE_DATA_API_KEY` | Replaced with `YOUR_YOUTUBE_DATA_API_KEY`. |
| `NEXT_PUBLIC_GOOGLE_MAPS_KEY` | Replaced with `YOUR_GOOGLE_MAPS_API_KEY`. |
| Service-account email | Replaced with `hyperscope-cloudrun@YOUR_GCP_PROJECT_ID.iam.gserviceaccount.com` placeholder. |
| `gcp-service-account.json` | Never committed. Path is in `.gitignore`. |
| GCP project ID, project number, RAG corpus resource ID | Retained in some data ledgers (`backend/data/rag_*_uploads.json`) for schema reference, but they are non-secret identifiers (read access is IAM-gated). |

## What's safe to commit

- `.env.example`, `backend/.env.example`, `frontend/.env.local.example` — placeholders only.
- All source code under `backend/`, `frontend/`, `coaching/`.
- `backend/data/atlas.sqlite` — public-record facility/concern/operator data, no PII.
- JSON ledgers in `backend/data/*.json` — corpus indices, source URLs, scoring.

## What's blocked by `.gitignore`

- `**/.env` and `**/.env.*` (except `.env.example` and `.env.local.example`)
- `**/gcp-service-account*.json`, `**/service-account*.json`, `**/credentials*.json`
- `*.pem`, `*.key`, `*.p12`, `*.pfx`
- `client_secret*.json`
- `backend/data/cache/` (bulk PDF cache, ~830 MB)
- `backend/data/transcripts/`, `*.log`, `*.b64`, `_*.b64`
- `vendor/` (third-party RocketRide framework — clone upstream separately)

## Pre-commit checklist for contributors

Before pushing to a public branch, run:

```bash
# 1. Scan for any AIza* (Google API key prefix), sk-* (OpenAI/Anthropic), gh*_ (GitHub PAT), AKIA/ASIA (AWS)
git diff --cached | grep -E '(AIzaSy[A-Za-z0-9_-]{30,}|sk-[a-zA-Z0-9]{20,}|gh[opsu]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16})' && echo "SECRET FOUND — abort" || echo "clean"

# 2. Confirm no .env files staged (only .env.example)
git diff --cached --name-only | grep -E '\.env(\.|$)' | grep -v '\.example$' && echo "env file staged — abort" || echo "clean"

# 3. Confirm no service-account JSON staged
git diff --cached --name-only | grep -iE '(service-account|credentials|client_secret).*\.json$' && echo "creds file staged — abort" || echo "clean"
```

If any check returns content, **do not commit**. Re-scrub or unstage the file.

## Reporting a secret leak

If you find a credential that slipped through, file a private issue and the maintainer will rotate the affected key and force-push a scrubbed history.
