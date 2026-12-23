# Plan: Tickets, handover and staff desk

- Spec: specs/phase-2/06-tickets-handover/spec.md
- Status: Checked


## 1. Goal
<!-- Same goal as the spec, in 1 or 2 lines. -->
Implement Phase 2 Feature 6 so tickets/refunds are persisted in SQLite, handovers create safe trackable tickets, `request_refund` decides refunds in code (T8/X2), and staff can manage/approve refund tickets from the terminal.

## 2. Current state
<!-- What exists now? What is missing? 3 to 6 bullets. -->
- Branch is `feature/06-tickets-handover` (created from current HEAD). Feature 5 code exists on `feature/05-customer-agent` (`86964ee`) but is **not on this branch yet**; Feature 6 implementation depends on Feature 5 files (`copilot/customer_agent.py`, Phase 2 API/tests). Before coding Feature 6, merge/cherry-pick/rebase Feature 5 onto this branch (or recreate branch from Feature 5) so A1-A12 remain intact.
- `copilot/tickets.py` is a minimal Feature 5 stub: has `REASONS/STATUSES/MOVES/detect_handover` and a basic `TicketDesk` (create/get/for_customer/add_note/open_tickets/set_status/reply) with partial T7 behavior. Missing full T2 schema/validation, T6 triage hook/fallback, T9/T12 integration points, and `approve_refund_ticket`/`reject_refund_ticket`.
- `copilot/customer_agent.py` (Feature 5) has 8 tools and creates `refund_review` tickets for eligible refunds, but does **not** implement T8/X2: it must pay eligible refunds <= Rs 1000 at once via `store.issue_refund` and only ticket refunds > Rs 1000.
- `copilot/store.py` has refund rules (`check_refund`/`issue_refund`) and in-memory refund records, but no `db_path` SQLite persistence for refunds/tickets (X3/R13 after restart).
- `copilot/api.py` (Feature 5) already detects handover before agent run and appends ticket info (T4/T9 shell), but it needs to match final ticket/log/error behavior and keep contract shapes.
- `copilot/cli.py` has chat/rebuild-index/logs only; no `staff tickets|ticket|reply|status|approve|reject` commands (T11).

## 3. Design
<!-- How will you build it? Which files will change? What will each do? Keep it short. -->

### Files to change / add
- `specs/phase-2/06-tickets-handover/spec.md` (this feature spec) - done.
- `specs/phase-2/06-tickets-handover/plan.md`, `tasks.md` - this plan/tasks.
- `copilot/tickets.py` - full ticket desk contract: SQLite persistence (T1/T2/X3), status rules (T3), duplicate-open-ticket rule (T7), safe create/get/list/open_tickets/reply/add_note/set_status, triage integration + fallback (T6/X4), handover detection (T4/T5), and `approve_refund_ticket` / `reject_refund_ticket` (T11/T8/R14).
- `copilot/store.py` - add optional `db_path` persistence for refunds (and Phase 1 tickets) per contract (X3, R13), load existing records on init, keep old no-db behavior unchanged.
- `copilot/customer_agent.py` - make `request_refund` follow T8/X2 in code (pay <=1000, ticket >1000, refuse/not-eligible/no leak), keep ownership via `runtime.context.customer_id` (A7/G14); ensure `create_ticket`/handover-related tool results expose ticket info safely; emit/log-safe behavior as needed.
- `copilot/api.py` - keep `/api/chat` contract (handover before agent, append ticket number/status/24h), wire ticket desk/store/search defaults for real config, log ticket/refund/escalation events with `customer_id` and no secrets (T12/A12), preserve Phase 1 routes.
- `copilot/cli.py` - add `staff tickets|ticket|reply|status|approve|reject` commands using configured DB/store desk; print clear errors.
- `tests/test_tickets.py` (new) - offline tests for T1-T13/X2-X4 rule IDs.
- `tests/test_customer_agent.py` / `tests/test_api_phase2.py` (existing Feature 5 tests) - only minimal updates if Feature 6 contract requires it; keep A1-A12 passing.

### Design decisions
- **Persistence (T1/X3):** `TicketDesk(db_path=...)` owns ticket SQLite table and loads/persists through SQLite (`:memory:` supported). `Store(db_path=...)` persists refunds in the same SQLite DB file (and may keep Phase 1 ticket table compatibility) so restarts see refunds and duplicate-refund protection (R13) still works.
- **Ticket schema (T2):** store all required fields (`ticket_id, customer_id, order_id, category, priority, status, reason, summary, chat_summary, created_at, updated_at, staff_reply, internal_note, sku, amount`). Validate summary 1-200 chars. Mask/trim chat summary to max 500 chars.
- **Status rules (T3):** enforce `MOVES` in code for every status change (`set_status`, `reply`, approve/reject flows). Closed is final.
- **Handover (T4/T5/T9):** keep `detect_handover(text)` priority `safety -> legal -> asked_for_human`. API checks handover before agent run (already in contract) and returns/appends ticket number + status + "Our team replies within 24 hours." Agent/tool-created tickets also return ticket fields.
- **Triage (T6/X4/R19-R23):** add a `triage_message` function (contract-named) used by ticket creation. It returns structured triage fields; apply priority rule "higher of reason and triage" (and urgent safety/legal rules as applicable). If triage fails, fall back to reason defaults and still create ticket.
- **Duplicate open ticket (T7):** when creating, if same customer has open ticket for same `order_id` (or same `reason` when no order), add note and return existing ticket (`existing: True`).
- **Refunds (T8/X2/R7-R14):** `request_refund` tool (customer agent) decides in code using `Store.check_refund` then `Store.issue_refund`. Eligible amount <= 1000 => pay now (`result: "paid"`). Eligible amount > 1000 => create `refund_review` ticket with refund payload (`sku`, `amount`, `refund_reason`) and no payment (`result: "ticket"`). Not eligible => refused (`result: "refused"`). Another customer's order/unknown behaves as unknown (A7).
- **Staff desk (T11/T13):** terminal commands call desk/store functions only. `approve_refund_ticket` rechecks/refunds through `store.issue_refund`; if not eligible, no money paid and clear error returned. `reject_refund_ticket` records reason as staff reply and resolves ticket. No customer API/tool path can approve/reject/change status.
- **Logs (T12/A12):** emit JSONL events `ticket_created`, `ticket_updated`, `escalated`, `refund_paid`, `refund_ticket` with required keys; include `customer_id` where applicable; never log tokens/keys.

## 4. Contract impact
<!-- Do we change any names, inputs, outputs, log fields or endpoints from TECH-REQUIREMENTS.md? -->
<!-- If yes: stop and ask the lead first. If no: write "None". -->
None intended. Will follow Phase 2 contract names/signatures in `TECH-REQUIREMENTS-PHASE-2.md` (notably `tickets.py`, `Store(..., db_path=None)`, `request_refund` return shapes, `/api/chat` behavior, staff CLI commands, log event names/keys). Any ambiguity (e.g. triage function location/name details beyond contract text) will be resolved by matching contract-visible behavior and existing tests.

## 5. Test plan
<!-- List the tests you will write. Give each a name and the rule it checks. -->
<!-- Example: test_R11b_day_8_is_too_late checks R11 -->
Tests are offline (no real model/embeddings/Pinecone/network). Use `tmp_path`/`:memory:`/fake store helpers/`TestClient` as needed.

- `test_T1_ticketdesk_persists_in_sqlite_file` (T1/X3) - ticket saved in DB file is still present after reopening desk.
- `test_T2_ticket_has_required_fields` (T2) - created ticket contains all required fields and refund payload fields.
- `test_T3_status_moves_allowed_and_blocked` (T3) - allowed transitions succeed; invalid/closed transition rejected.
- `test_T4_T5_detect_handover_priority_and_human_phrases` (T4/T5) - safety/legal/asked_for_human detection and phrase matching.
- `test_T6_triage_failure_keeps_ticket_with_defaults` (T6/X4) - triage exception does not lose ticket; defaults used.
- `test_T7_duplicate_open_ticket_reuses_and_adds_note` (T7) - same issue reuses open ticket, adds note, `existing=True`.
- `test_T8_eligible_1000_or_less_paid_at_once` (T8/X2/R14) - C-101 QB-1001 F-102 expired/spoiled case pays Rs 520.
- `test_T8_over_1000_creates_refund_review_ticket` (T8/X2) - C-103 QB-1003 E-401 not_working creates high refund_review ticket, no payment.
- `test_T8_refund_refused_when_not_eligible` (T8/R7-R13/A7) - ineligible/other-customer case refused, no refund/ticket leak.
- `test_T9_chat_handover_reply_includes_ticket_and_24_hours` (T9/T4) - API/chat reply includes ticket number/status and 24-hour message.
- `test_T10_customer_ticket_view_hides_internal_fields` (T10) - `for_customer` returns only safe fields.
- `test_T11_open_tickets_sorted_urgent_then_oldest` (T11) - urgent first, then oldest.
- `test_T11_approve_refund_ticket_pays_and_resolves` (T11/T8/R14/X3) - approve pays eligible refund and resolves ticket.
- `test_T11_approve_ineligible_ticket_pays_nothing` (T11/R14) - no payment when no longer eligible.
- `test_T11_reply_and_reject_ticket_update_status` (T11/T3) - reply -> waiting_on_customer; reject -> resolved with reason.
- `test_T12_ticket_and_refund_events_logged` (T12/A12) - required log events/keys written; no secrets.
- `test_X3_refunds_persist_after_restart` (X3/R13) - refund remains after reopening same DB; duplicate refund blocked.

(If needed, I may add a small test for `detect_handover` safety-before-legal ordering and for request_refund result shape to reach >=12 and cover contract.)

## 6. Risks
<!-- What could go wrong? What will you do about it? -->
- Feature 5 files/commit are not on this branch: merging/rebasing may create conflicts. Mitigation: bring in Feature 5 first, run `uv run pytest` before Feature 6 changes.
- Triage contract mentions `triage_message`/R19-R23 but no triage module exists: wrong placement may break hidden tests. Mitigation: implement contract name/signature-compatible function and keep fallback safe.
- Refund persistence overlaps Phase 1 store behavior: could break existing tests. Mitigation: keep `db_path=None` path identical; add targeted persistence tests.
- Customer-agent `request_refund` currently tickets all eligible refunds: changing to pay-small-now may affect existing tests. Mitigation: update/extend tests only where Feature 6 contract requires.
- Logging secrets accidentally: Mitigation: reuse existing JSONL logger, never include tokens/keys, test log contents.

## 7. Done checklist
- [ ] All spec acceptance criteria have a test
- [ ] All tests pass (`uv run pytest`)
- [ ] Phase 1 tests still pass (or X1-X5 changes are intentional)
- [ ] Spec, plan and tasks are updated and match the code
- [ ] No secrets or `.env` committed
- [ ] No stray files (`db/`, `qdrant_data/`, logs, caches)

## 8. Changes from the spec
<!-- If you had to change something from the spec while building, write it here. -->
<!-- If nothing changed, leave this section as "None". -->
None.

