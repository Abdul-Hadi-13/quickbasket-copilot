# Tasks: Persistent Neon Storage for the Web Portals

- Plan: specs/05-neon-persistence/plan.md

- [x] 1 (NP1-NP4): Write failing tests in `tests/test_persistence.py` using the fake model and offline repository | Done: `uv run pytest tests/test_persistence.py -q` was red, then 7 passed
- [x] 2 (NP1/NP2): Add checkpoint save/load to both repositories in `copilot/db.py` | Done: offline + Neon methods added
- [x] 3 (NP3): Add `copilot/checkpoints.py` (JSON-safe persistent checkpointer) | Done: thread-safe state save/load
- [x] 4 (NP2): Add `Store.restore_records()` and wire repository into `copilot/runtime.py` | Done: approvals, messages, tickets/refunds persist
- [x] 5 (NP1): Inject repository in `copilot/api.py` (from `DATABASE_URL` when not explicitly passed) | Done: `app.state.repository` exposed
- [x] 6 (NP1-NP4): Run full tests + frontend build, fix failures | Done: `uv run pytest -q` => 104 passed; `cd frontend && npm run build` passes
- [x] 7: Update `.env.example`, README, and mark spec/plan/tasks done | Done: docs describe persistence and env var

Notes:
- No new packages installed.
- No secrets in code, docs, tests, or commits.
- Guardrails and business rules unchanged.
