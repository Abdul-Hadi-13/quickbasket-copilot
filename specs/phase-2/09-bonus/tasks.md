# Tasks: Phase 2 bonus features

- Spec: specs/phase-2/09-bonus/spec.md
- Plan: specs/phase-2/09-bonus/plan.md

Do one task at a time. Check it works before moving to the next. Commit after each task.

- [x] 0. Write and commit spec.md, plan.md, tasks.md for B1-B6
- [x] 1 (B1): Add keyword + vector hybrid search in `copilot/knowledge.py` + offline tests; real E1 20/20
- [x] 2 (B2): Add SLA reply-time targets (urgent 1h, high 4h, normal 24h, low 48h) and overdue-first ordering in `copilot/tickets.py`/`cli.py` + tests
- [x] 3 (B3): Add staff-protected Phase 2 ticket/refund API endpoints in `copilot/api.py` delegating to `TicketDesk`/R14 rules + tests
- [x] 4 (B3): Add password-protected Phase 2 staff web page (`web/staff.html`, `web/staff.js`) + checks
- [x] 5 (B4): Add `POST /api/chat/stream` SSE and stream consumer in `web/app.js` with fallback; keep all guardrails + tests
- [x] 6 (B5): Add opt-in LangSmith tracing config in `copilot/config.py`/`.env.example` + tests
- [x] 7 (B6): Add Phase 2 deployment config (`vercel.json`), CI workflow (`.github/workflows/test.yml`), README deploy guide + checks

## Manual checks (tick while trying)
- [x] Hybrid search finds exact-keyword help page in web chat (live SSE + E1 20/20).
- [x] Staff web page logs in with staff password, shows overdue first, replies, approves/rejects a refund (offline + live auth checks).
- [x] Web chat shows progress while working and screened final reply only (live SSE smoke).
- [x] CI passes with no API keys; deploy config matches `web/` + `copilot/api.py`.
