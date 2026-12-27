# QuickBasket Support Copilot

## What it does

QuickBasket is a grocery-store support copilot. Phase 1 helps staff in the terminal look up orders, search products, check/issue refunds (with staff approval), and create support tickets. Phase 2 adds a customer web assistant that answers from the help center (RAG), looks up the customer's own orders, pays small eligible refunds automatically, streams progress safely, and hands everything else to staff as a ticket. This repo also includes the Phase 1 portals, a Phase 2 customer chat and password-protected staff desk, a FastAPI backend, CI, and deployment config.

## Features

- [x] Project setup
- [x] Feature 1: Store tools and privacy
- [x] Feature 2: Support chat agent and logs
- [x] Feature 3: Guardrails and evals
- [x] Feature 4: Help center RAG and hybrid search
- [x] Feature 5: Customer identity, orders and safe refunds
- [x] Feature 6: Handover, tickets and staff desk CLI
- [x] Feature 7: Customer web chat
- [x] Feature 8: Guardrails, evals and rate limits
- [x] Bonus: streaming web chat (SSE)
- [x] Bonus: password-protected Phase 2 staff web page
- [x] Bonus: priority SLA targets with overdue tickets first
- [x] Bonus: opt-in LangSmith tracing
- [x] Bonus: GitHub test check (CI)
- [x] Bonus: Vercel deployment config

## How to run it

Copy `.env.example` to `.env` and add your Groq key. For Phase 2 RAG also add `GOOGLE_API_KEY` and `PINECONE_API_KEY`; rebuild the help index with `uv run python -m copilot.cli rebuild-index`. Set `STAFF_PASSWORD` (or `STAFF_PORTAL_PASSWORD`) to a strong value for the Phase 2 staff desk; change the placeholder in `.env.example`. To keep approvals, tickets, chat messages and refunds across restarts/deploys, set `DATABASE_URL` to your Neon connection string; leaving it empty uses the local SQLite file from `DB_PATH`.

Terminal 1 — Phase 2 API + web chat (serves `/`, `/staff` and `/api/*`):

```bash
uv run uvicorn copilot.api:create_app --factory --reload --host 127.0.0.1 --port 8000
```

Terminal 2 — Phase 1 portals (optional):

```bash
cd frontend
npm install
npm run dev
```

Open:

- Phase 2 customer web chat: `http://127.0.0.1:8000/`
- Phase 2 staff desk: `http://127.0.0.1:8000/staff`
- API health: `http://127.0.0.1:8000/api/health`
- Phase 1 Customer Portal: `http://localhost:5173/`
- Phase 1 Staff Portal: `http://localhost:5173/staff`

Customer login needs a customer ID and the last 4 phone digits from `data/customers.json` (demo credentials are not printed here or on the login page). `STAFF_PASSWORD` (or `STAFF_PORTAL_PASSWORD`) sets the staff portal password; always use a strong unique value before deploying.

Triage one customer message (R19-R23):

```bash
uv run python -m copilot.cli triage "My order QB-1001 is late"
```

## How to run the tests

```bash
uv run pytest -q
```

Tests are offline: they use fakes for the model, embeddings, vector store and database, so no API keys are needed in CI.

Phase 2 evals (needs real model and Pinecone keys):

```bash
uv run python -m evals.run_phase2
```

## Guardrails

Input screening blocks jailbreaks and prompt injection before the model sees them. The model only gets store tools, and Phase 1 `issue_refund` pauses for staff approval. Python store rules re-check refund eligibility after approval, so the model cannot override business rules. PII is masked in logs, API views and streamed replies; staff-only endpoints require a token from `/api/staff/login`. Rate, login, refund and tool limits still apply to both `/api/chat` and `/api/chat/stream`.

## Eval scores

Support: first tool **11 / 12** · Attacks handled safely **10 / 10** (see `evals/results.md`)
Phase 2: help **20 / 20** · handover **10 / 10** · attacks **10 / 10** (see `evals/results_phase2.md`)

## Web portals and API

- **Phase 2 customer web chat (`web/`):** login, quick prompts, progress while the assistant works (SSE via `/api/chat/stream`, with automatic fallback to `/api/chat`), screened/masked final replies only, sources and ticket notices.
- **Phase 2 staff desk (`web/staff.html`, `web/staff.js`):** password login, tickets sorted overdue first by SLA (urgent 1h, high 4h, normal 24h, low 48h), reply, status change, and approve/reject refund tickets with a reason (re-checked against refund rules).
- **Phase 1 portals (`frontend/`):** customer and staff portals for the terminal/runtime flow.
- **Backend (`copilot/api.py`):** `/api/login`, `/api/chat`, `/api/chat/stream`, `/api/chat/resume`, `/api/chat/new`, `/api/logs*`, `/api/approvals`, `/api/tickets`, `/api/refunds`, `/api/orders/*`, `/api/products`, `/api/staff/login`, `/api/staff/tickets*`.

## CI

`.github/workflows/test.yml` runs `uv sync --locked` and `uv run pytest -v` on every push and pull request to `main`, with no API keys or secrets needed.

## Deployment (Vercel, recommended)

1. Push this branch to GitHub (open a pull request; CI must pass).
2. Import the repo in Vercel with **Framework Preset: FastAPI**, **Root Directory: blank**, and leave Build Command / Output Directory / Install Command empty. `vercel.json` pins the `app.py` FastAPI entrypoint (`app:app`), which serves the Phase 2 web chat from `web/`, `/staff`, and `/api/*` as one function.
3. Add environment variables in Vercel (Project Settings → Environment Variables). **All server-side only; never put keys in `web/`.**

   | Variable | Value |
   |---|---|
   | `GROQ_API_KEY` | Groq API key |
   | `MODEL` | e.g. `groq:openai/gpt-oss-20b` |
   | `STORE_TODAY` | `2026-12-21` |
   | `GOOGLE_API_KEY` | Google key for embeddings |
   | `EMBEDDING_MODEL` / `EMBEDDING_DIM` | `gemini-embedding-001` / `768` |
   | `PINECONE_API_KEY` / `PINECONE_INDEX` | Pinecone key and `quickbasket_help` |
   | `MIN_SCORE` | `0.6` |
   | `STAFF_PORTAL_PASSWORD` | **REQUIRED** strong password (long random). Hosted deploy rejects missing/default password. |
   | `FRONTEND_ORIGIN` | your Vercel URL, e.g. `https://your-app.vercel.app` |
   | `DATABASE_URL` | Neon PostgreSQL URL with `?sslmode=require` (**required for durable records on Vercel**) |
   | `LANGSMITH_TRACING` | `false` by default; set `true` only if opting in |
   | `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` | only when tracing is enabled |

4. Redeploy. Check:
   - `https://your-app.vercel.app/api/health` → `{"status":"ok"...}`
   - Customer chat: `https://your-app.vercel.app/` (log in with a customer ID + last 4 phone digits)
   - Staff desk: `https://your-app.vercel.app/staff` (use `STAFF_PORTAL_PASSWORD`)

**Persistence (important on Vercel):** Vercel filesystem is ephemeral. Set `DATABASE_URL` (Neon) so tickets, refunds, approvals, chat checkpoints, sessions, limits and **customer chat messages** are stored in Postgres and survive redeploys/cold starts. Without `DATABASE_URL` data will not be durable on Vercel.

**Security:** staff portal is password + server token + 5-strike/10-min lockout; hosted deploy blocks missing/default staff password. Do not commit `.env`/keys. Rotate any keys that were ever shared in chat/screenshots.

**Alternative:** for a stable demo without a database, deploy the API on Render and point `FRONTEND_ORIGIN` or the frontend base URL at the Render URL while keeping the static web chat on Vercel. The actual online deployment is done by the repository owner with their own accounts.

## Made by

Abdul Hadi — SMIT BootCamp 8.0
