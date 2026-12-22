# Tasks: Web Portals and Vercel Deployment

- Plan: specs/04-web-portals/plan.md

- [x] 1 (WP6/WP1): Add API runtime + FastAPI app factory (`copilot/runtime.py`, `copilot/api.py`, `api/index.py`) with chat/health endpoints using existing agent/store; add deps (`fastapi`, `uvicorn`) | Done: `uv run pytest tests/test_api.py -k "WP6a or WP1a" -q` passes
- [x] 2 (WP3): Add HITL resume endpoint (`/api/chat/resume`) and tests for approve/reject | Done: `uv run pytest tests/test_api.py -k "WP3a or WP3b" -q` passes
- [x] 3 (WP4): Add logs/tickets/refunds/approvals/order/product endpoints and tests | Done: `uv run pytest tests/test_api.py -k "WP4a or WP4b" -q` passes
- [x] 4 (WP1/WP2): Create React+Vite frontend Customer Portal (`/`) with chat UI (English+Roman Urdu) | Done: `cd frontend && npm run build` passes
- [x] 5 (WP3/WP4): Add Staff Portal (`/staff`) with approval, order/product lookup, tickets/refunds/log panels | Done: `cd frontend && npm run build` passes
- [x] 6 (WP7/WP8): Add `vercel.json`, `requirements.txt`, README/deploy notes, .gitignore updates | Done: config files exist and local run commands documented
- [x] 7: Run full tests (`uv run pytest -q`) and frontend build; smoke test API locally | Done: tests/build/browser smoke test pass
- [x] Extra: Staff password login + protected staff APIs (`STAFF_PORTAL_PASSWORD`, `/api/staff/login`) | Done: customer cannot approve/reject or read staff data
- [x] Last: Mark spec done and update README checklist | Done: docs match behavior

Notes:
- Asked before installing packages (approved).
- No secrets committed.
- Guardrails not weakened.
