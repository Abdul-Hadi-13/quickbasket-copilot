# Tasks: Web Portals and Vercel Deployment

- Plan: specs/04-web-portals/plan.md

- [ ] 1 (WP6/WP1): Add API runtime + FastAPI app factory (`copilot/runtime.py`, `copilot/api.py`, `api/index.py`) with chat/health endpoints using existing agent/store; add deps (`fastapi`, `uvicorn`) | Done when: `uv run pytest tests/test_api.py -k "WP6a or WP1a" -q` passes
- [ ] 2 (WP3): Add HITL resume endpoint (`/api/chat/resume`) and tests for approve/reject | Done when: `uv run pytest tests/test_api.py -k "WP3a or WP3b" -q` passes
- [ ] 3 (WP4): Add logs/tickets/refunds/order/product endpoints and tests | Done when: `uv run pytest tests/test_api.py -k "WP4a or WP4b" -q` passes
- [ ] 4 (WP1/WP2): Create React+Vite frontend Customer Portal (`/`) with chat UI (English+Roman Urdu) | Done when: `cd frontend && npm run build` passes
- [ ] 5 (WP3/WP4): Add Staff Portal (`/staff`) with approval, order/product lookup, tickets/refunds/log panels | Done when: `cd frontend && npm run build` passes
- [ ] 6 (WP7/WP8): Add `vercel.json`, `requirements.txt`, README/deploy notes, .gitignore updates | Done when: config files exist and local run commands documented
- [ ] 7: Run full tests (`uv run pytest -q`) and frontend build; smoke test API locally | Done when: tests/build pass
- [ ] Last: Mark spec done and update README checklist | Done when: docs match behavior

Notes:
- Ask before installing packages (done).
- No secrets committed.
- Do not weaken guardrails.
