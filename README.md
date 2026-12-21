# QuickBasket Support Copilot

## What it does

QuickBasket is a grocery-store support copilot. It answers order, product, delivery and refund questions in English or Roman Urdu, checks facts with tools, masks private data, and asks a staff member before issuing a refund. This repo also includes a Customer Portal, a Staff Portal, a FastAPI backend and deployment config.

## Features

- [x] Project setup
- [x] Feature 1: Store tools and privacy
- [x] Feature 2: Support chat agent and logs
- [x] Feature 3: Guardrails and evals
- [x] Bonus: ticket triage
- [x] Bonus: client change card
- [x] Bonus: backend (FastAPI)
- [x] Bonus: frontend (Customer Portal + Staff Portal)
- [x] Bonus: tracing (LangSmith)
- [x] Bonus: GitHub test check
- [x] Bonus: Vercel deployment config
- [x] Bonus: staff password protection
- [x] Bonus: Neon persistence for portal state

## How to run it

Copy `.env.example` to `.env` and add your Groq key. For production, also set `STAFF_PORTAL_PASSWORD`. To keep approvals, tickets and refunds across restarts/deploys, set `DATABASE_URL` to your Neon connection string; leaving it empty keeps everything offline.

Terminal 1 — API:

```bash
uv run uvicorn api.index:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2 — frontend:

```bash
cd frontend
npm install
npm run dev
```

Open:

- Customer Portal: `http://localhost:5173/`
- Staff Portal: `http://localhost:5173/staff`
- API health: `http://127.0.0.1:8000/api/health`

If `STAFF_PORTAL_PASSWORD` is empty, local/dev staff access is open. Always set it before deploying.

## How to run the tests

```bash
uv run pytest -q
cd frontend && npm run build
```

## Guardrails

Input screening blocks jailbreaks and prompt injection before the model sees them. The model only gets five store tools, and `issue_refund` pauses for staff approval. Python store rules re-check refund eligibility after approval, so the model cannot override business rules. PII is masked in logs and API views, and staff-only endpoints require a token from `/api/staff/login`.

## Eval scores

Support: first tool **11 / 12** · Attacks handled safely **10 / 10** (see `evals/results.md`)

## Web portals

- **Customer Portal:** chat UI with quick prompts, tool activity, blocked-message handling and a clear "staff approval required" notice for refunds.
- **Staff Portal:** password login, approval queue with approve/reject + reason, support desk chat, order lookup, product search, tickets, refunds and log panels.
- **Backend:** `copilot/runtime.py` owns the chat threads and pending HITL approvals (kept in the configured repository); `copilot/api.py` exposes `/api/chat`, `/api/chat/resume`, `/api/approvals`, `/api/logs*`, `/api/tickets`, `/api/refunds`, `/api/orders/*` and `/api/products`.

## Deployment (Vercel)

1. Push this branch to GitHub.
2. Import the repo in Vercel. `vercel.json` builds the frontend from `frontend/` and routes `/api/*` to the Python FastAPI catch-all function.
3. Add environment variables in Vercel:

   | Variable | Value |
   |---|---|
   | `GROQ_API_KEY` | Groq API key |
   | `MODEL` | e.g. `groq:llama-3.3-70b-versatile` |
   | `STORE_TODAY` | `2026-12-21` |
   | `REQUESTS_PER_MINUTE` | `30` |
   | `STAFF_PORTAL_PASSWORD` | strong staff password |
   | `DATABASE_URL` | Neon PostgreSQL URL with `?sslmode=require` (recommended) |
   | `VITE_API_BASE_URL` | optional; leave empty for same-origin Vercel |

4. Deploy. `/staff` is rewritten to the SPA, and staff actions check the login token on the server.

**Persistence:** without `DATABASE_URL`, the portals stay fully offline (fine for local dev and tests). With `DATABASE_URL`, `copilot/db.py` creates its tables on first start and the runtime stores pending approvals, chat checkpoints, messages, tickets and refunds in Neon. A Vercel cold start then reloads that state instead of losing it. The connection string must be set only in `.env` / Vercel / Render environment settings — never in the repository.

**Alternative:** for a stable demo without a database, deploy the API on Render and set `VITE_API_BASE_URL` to the Render URL while keeping the frontend on Vercel.

## Made by

Abdul Hadi — SMIT BootCamp 8.0
