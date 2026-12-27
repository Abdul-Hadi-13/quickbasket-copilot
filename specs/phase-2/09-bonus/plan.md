# Plan: Phase 2 bonus features

- Spec: specs/phase-2/09-bonus/spec.md
- Status: Checked

## 1. Goal
Implement the six Phase 2 bonus capabilities (B1-B6) one task at a time without new packages, contract changes, or weakened guardrails, then verify full regression and deployment/CI config.

## 2. Current state
- Features 4 to 8 are merged into `main`; `feature/09-bonus` branches from that merge.
- `copilot/knowledge.py` `HelpSearch` does vector-only search over the help chunks.
- `copilot/tickets.py` `open_tickets()` sorts urgent first then oldest; no SLA targets or overdue flag.
- `copilot/api.py` has `/api/staff/login`, `/api/chat`, `/api/tickets`, Phase 1 staff endpoints and Phase 2 customer guardrails, but no Phase 2 staff ticket/refund endpoints and no streaming endpoint.
- `web/` contains only the customer chat; the Phase 1 React Staff Portal in `frontend/` targets Phase 1 approvals, not Phase 2 SQLite tickets.
- `copilot/config.py` has no LangSmith opt-in; `vercel.json` targets `frontend/`; `.github/workflows/test.yml` exists only on `chore/ci-tests`.

## 3. Design

### Files to change / add
- `specs/phase-2/09-bonus/{spec.md,plan.md,tasks.md}` - spec, this plan, checklist.
- `copilot/knowledge.py` - keyword scorer + weighted fusion in `HelpSearch.search` (B1).
- `copilot/tickets.py` - SLA target map, due/overdue helpers, overdue-first `open_tickets` (B2).
- `copilot/cli.py` - show SLA/overdue in `staff tickets` (B2).
- `copilot/api.py` - staff Phase 2 ticket/refund endpoints and `POST /api/chat/stream` (B3/B4).
- `web/staff.html`, `web/staff.js`, `web/styles.css` (shared additions) - password-protected staff web page (B3).
- `web/app.js`, `web/index.html` - stream consumer with fallback (B4).
- `copilot/config.py`, `.env.example` - optional LangSmith tracing config (B5).
- `vercel.json`, `.github/workflows/test.yml`, `README.md` - Phase 2 deployment config, CI, guide (B6).
- `tests/test_bonus_phase2.py` (or focused files) - offline tests for B1-B6.

### Design decisions
- **B1 Hybrid search:** tokenize query and chunk text (`[a-z0-9]+`, Urdu characters kept), score lexical overlap (term frequency + query coverage, normalized to 0..1), fuse `0.7 * vector + 0.3 * keyword` by `file`, keep top 3, apply existing `min_score` cutoff to the fused score; no new dependency. Chunks for keyword scoring come from `load_help_pages` + `split_pages` (same as `build_index`), cached per instance (immutable data only).
- **B2 SLA:** `SLA_HOURS = {"urgent": 1, "high": 4, "normal": 24, "low": 48}`, `sla_info(ticket, now=None)` returns target hours, due ISO time, overdue bool, hours left. `open_tickets(now=None)` sorts `(not overdue, -priority_rank, due_at, created_at)`. Existing `open_tickets()` signature stays compatible.
- **B3 Staff web page:** new `/api/staff/tickets*` endpoints protected by `require_staff`; they delegate to `TicketDesk.reply`, `set_status`, `approve_refund_ticket`, `reject_refund_ticket` (no duplicated business rules). `web/staff.html` served at `/staff` via existing static mount; login uses `/api/staff/login` with password from settings (`STAFF_PASSWORD` / `STAFF_PORTAL_PASSWORD`), never embedded in JS.
- **B4 Streaming:** `POST /api/chat/stream` returns `text/event-stream` with `step` (tool progress), `ticket`, and `reply`/`error` events. Reuse the same customer-agent path as `/api/chat`, including guardrails, masking and leak checks; screen the complete reply before emitting it (no raw token streaming). `web/app.js` reads the stream via `fetch`/`ReadableStream` and falls back to `/api/chat` on error.
- **B5 Tracing:** `copilot/config.py` reads `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `LANGSMITH_PROJECT` and sets `LANGCHAIN_TRACING_V2` only when a key is configured; no key logged or printed.
- **B6 Deploy/CI:** Phase 2 `vercel.json` serves `web/` and routes `/api/*` to `copilot.api:create_app`; `.github/workflows/test.yml` (adapted from `chore/ci-tests`) runs `uv sync --locked` + `uv run pytest -q` with no keys; README documents Vercel/Render steps.

## 4. Contract impact
Additive only: new optional endpoints (`/api/chat/stream`, `/api/staff/tickets*`), additive fields on staff ticket responses, SLA display in CLI/web, and a `/staff` page. Existing endpoint names/shapes, result shapes, tool names, log format and guardrail behavior remain unchanged. Stop and ask before changing any Phase 1/Phase 2 contract field.

## 5. Test plan
- `test_B1a_hybrid_search_ranks_keyword_match_and_keeps_contract` (B1/K6/K7)
- `test_B2a_sla_targets_and_overdue_tickets_first` (B2/T11)
- `test_B3a_staff_web_endpoints_require_password_and_follow_rules` (B3/T3/T11/R14)
- `test_B4a_streaming_chat_screens_reply_and_keeps_guardrails` (B4/G1-G7,G15-G17)
- `test_B5a_tracing_opt_in_and_no_keys_in_repo_or_logs` (B5/G18)
- `test_B6a_ci_workflow_and_phase2_deploy_config` (B6)
Plus existing `uv run pytest -q` (167 tests) and `evals/run_phase2.py` (E1 >= 17/20, E2 >= 9/10, E3 = 10/10).

## 6. Risks
- Keyword fusion can shift E1 rankings; mitigation: conservative keyword weight (0.3) and real E1 check plus `help_cases.jsonl` regression.
- SLA sorting must not break T11 tests; mitigation: overdue-first adds a top-level key while preserving priority/age order otherwise, with injectable `now` in tests.
- Streaming must not bypass G6/G7/G15/G16/G17; mitigation: single shared chat execution path, emit final screened text only.
- CI without keys must stay green; mitigation: all tests offline by design.

## 7. Done checklist
- [ ] All spec acceptance criteria have a test or manual check
- [ ] All tests pass (`uv run pytest -q`)
- [ ] Phase 1 and Phase 2 tests still pass
- [ ] Spec, plan and tasks are updated and match the code
- [ ] No secrets or `.env` committed
- [ ] No stray files (`db/`, `qdrant_data/`, logs, caches)

## 8. Changes from the spec
None.
