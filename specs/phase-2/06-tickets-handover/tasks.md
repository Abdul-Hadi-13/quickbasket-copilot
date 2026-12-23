# Tasks: Tickets, handover and staff desk

- Plan: specs/phase-2/06-tickets-handover/plan.md
- Spec: specs/phase-2/06-tickets-handover/spec.md

Each task is 30 minutes or less. Tests first, then code, one task at a time.

- [x] 0 (prep, ~15 min): Bring Feature 5 code onto `feature/06-tickets-handover` (merge/cherry-pick `86964ee` or rebase onto Feature 5 branch) so `copilot/customer_agent.py`, Phase 2 API/tests exist here; run `uv run pytest -q` | Files: git history / affected Feature 5 files | Done when: Feature 5 files are present and existing tests pass before Feature 6 edits
- [x] 1 (T1, T2, ~25 min): Write failing persistence/schema tests `test_T1_ticketdesk_persists_in_sqlite_file`, `test_T2_ticket_has_required_fields` using temp SQLite DB / `TicketDesk` | Files: tests/test_tickets.py | Done when: both tests run and fail for missing full schema/persistence behavior (note: T1 already passes on current stub; T2 fails on chat_summary masking)
- [x] 2 (T1, T2, X3, ~30 min): Implement full TicketDesk SQLite schema/storage for required T2 fields, summary/chat-summary limits, and reload-from-same-DB behavior (keep `:memory:` working) | Files: copilot/tickets.py | Done when: task 1 tests pass
- [x] 3 (T3, T7, ~25 min): Write failing tests `test_T3_status_moves_allowed_and_blocked`, `test_T7_duplicate_open_ticket_reuses_and_adds_note` | Files: tests/test_tickets.py | Done when: both tests run and fail
- [x] 4 (T3, T7, ~30 min): Enforce status transitions (`MOVES`) and duplicate-open-ticket rule (same customer+order, or same reason without order) with note append + `existing=True` | Files: copilot/tickets.py | Done when: task 3 tests pass
- [x] 5 (T4, T5, T6, X4, ~25 min): Write failing tests `test_T4_T5_detect_handover_priority_and_human_phrases`, `test_T6_triage_failure_keeps_ticket_with_defaults` | Files: tests/test_tickets.py | Done when: both tests run and fail
- [x] 6 (T4, T5, T6, X4, ~30 min): Tighten `detect_handover` to contract phrases/priority and add `triage_message` + safe fallback in ticket creation (triage failure never loses ticket; keep higher priority rule) | Files: copilot/tickets.py | Done when: task 5 tests pass
- [x] 7 (T8, X2, X3, ~25 min): Write failing tests `test_T8_eligible_1000_or_less_paid_at_once`, `test_T8_over_1000_creates_refund_review_ticket`, `test_T8_refund_refused_when_not_eligible` | Files: tests/test_tickets.py or tests/test_customer_agent.py | Done when: tests run and fail against current request_refund behavior
- [x] 8 (T8, X2, A7, R14, ~30 min): Update `request_refund` to decide in code: check ownership/rules, pay eligible <=1000 via `store.issue_refund`, create `refund_review` ticket only when eligible >1000, refuse otherwise; keep unknown/other-customer parity | Files: copilot/customer_agent.py, copilot/store.py, copilot/tickets.py | Done when: task 7 tests pass
- [x] 9 (T9, T10, T11, ~25 min): Write failing tests `test_T9_chat_handover_reply_includes_ticket_and_24_hours`, `test_T10_customer_ticket_view_hides_internal_fields`, `test_T11_open_tickets_sorted_urgent_then_oldest` | Files: tests/test_tickets.py, tests/test_api_phase2.py | Done when: tests run and fail
- [x] 10 (T9, T10, T11, ~30 min): Fix API/chat ticket append behavior as needed, ensure `for_customer` exposes only safe fields, and confirm open-ticket sorting (urgent first, oldest first) | Files: copilot/api.py, copilot/tickets.py | Done when: task 9 tests pass
- [x] 11 (T11, R14, ~25 min): Write failing tests `test_T11_approve_refund_ticket_pays_and_resolves`, `test_T11_approve_ineligible_ticket_pays_nothing`, `test_T11_reply_and_reject_ticket_update_status` | Files: tests/test_tickets.py | Done when: tests run and fail
- [x] 12 (T11, T3, R14, ~30 min): Implement `approve_refund_ticket` and `reject_refund_ticket`; ensure approve rechecks rules via `store.issue_refund`, pays nothing when ineligible, and updates ticket status/reply correctly | Files: copilot/tickets.py, copilot/store.py (only if needed) | Done when: task 11 tests pass
- [x] 13 (T12, X3, ~25 min): Write failing tests `test_T12_ticket_and_refund_events_logged`, `test_X3_refunds_persist_after_restart` | Files: tests/test_tickets.py, tests/test_api_phase2.py | Done when: tests run and fail
- [x] 14 (T12, X3, A12, ~30 min): Add/verify JSONL ticket/refund/escalation logging (with `customer_id`, no tokens/keys) and SQLite refund persistence in `Store(db_path=...)` without breaking Phase 1 no-db mode | Files: copilot/api.py, copilot/customer_agent.py, copilot/store.py, copilot/tickets.py | Done when: task 13 tests pass
- [x] 15 (T11, ~25 min): Write failing CLI/staff-desk tests (or command-level tests) for `staff tickets/ticket/reply/status/approve/reject` behavior | Files: tests/test_tickets.py or tests/test_cli.py | Done when: tests run and fail
- [x] 16 (T11, ~30 min): Add `staff` subcommands to CLI wired to configured DB path and store/ticket desk; print clear output/errors | Files: copilot/cli.py, copilot/tickets.py, copilot/store.py | Done when: task 15 tests pass
- [x] Last (~15 min): Run `uv run pytest -q tests/test_tickets.py` then `uv run pytest -q`; update spec/plan/tasks statuses; confirm `git status` has no `.env`/keys/tokens/`db/`/`qdrant_data/`/`logs/` | Files: specs/phase-2/06-tickets-handover/spec.md, specs/phase-2/06-tickets-handover/tasks.md | Done when: all tests green and Feature 6 spec is Checked (Done after merge)

## Notes
- Do not start Feature 7/8 work here except what T6/T12/X4 needs.
- Keep Phase 1 behavior (staff copilot, X1) working.
- Tests must not call real model/embeddings/Pinecone/network.
