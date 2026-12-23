# Plan: Customer agent and backend

- Spec: specs/phase-2/05-customer-agent/spec.md
- Tech contract: TECH-REQUIREMENTS-PHASE-2.md sections 4-7 (`copilot/customer_agent.py`, `copilot/api.py`, `copilot/tickets.py`, `copilot/cli.py`)

## 1. Approach
Build the Phase 2 customer side in plain Python with the exact contract names. Add `copilot/customer_agent.py` for login helpers, `CustomerContext`, the 8 A4 tools, instructions (A5), memory per `customer_id:chat_id`, and `chat_once(...)` that returns reply/sources/ticket. Add `copilot/api.py` as a `create_app(...)` factory (FastAPI, `TestClient` friendly) that implements login/logout/chat/tickets/health, verifies bearer tokens, enforces CORS (A10), logs customer events with `customer_id` and no tokens (A12), and never crashes on tool/help failures (A11). Because Feature 5 depends on ticket/search interfaces but Feature 6 owns full ticket workflows, create a minimal `copilot/tickets.py` only for contract pieces Feature 5 needs (`REASONS`, `STATUSES`, `MOVES`, `detect_handover`, and a small SQLite `TicketDesk` with `create/get/for_customer/add_note`) and leave full staff desk/refund-approval behavior for Feature 6. Write tests first (one per acceptance criterion) using `ScriptedChatModel`, `fake_embeddings()`, `memory_vector_store()`, temp SQLite paths, and `TestClient` with injected fakes; no real model, embeddings, Pinecone, or network.

**Project decisions carried forward:** Pinecone is used instead of Qdrant in this repo (`memory_vector_store()` / `get_vector_client()`), but the `HelpSearch` interface/result shape is the same. Phase 2 API paths/shapes stay exactly as the contract (`/api/health`, `/api/login`, `/api/logout`, `/api/chat`, `/api/tickets`); preserve Phase 1 staff copilot and existing `frontend/` portal behavior by compatibility handling without changing the Phase 2 contract (X1). Never create a model inside copilot files except `config.py`; no global mutable state shared across stores/agents/desks/runtimes.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/customer_agent.py | new | `load_customers`, `check_login`, `CustomerContext`, `CUSTOMER_TOOL_NAMES`, `build_customer_agent`, `chat_once` and the 8 tools (A1-A7) |
| copilot/api.py | changed | `create_app(...)` + Phase 2 endpoints (`/api/health`, `/api/login`, `/api/logout`, `/api/chat`, `/api/tickets`) with token auth, CORS, 401/429, safe errors, customer logging (A8-A12); keep Phase 1 portal/staff behavior working (X1) |
| copilot/tickets.py | new (minimal for Feature 5) | `REASONS`, `STATUSES`, `MOVES`, `detect_handover`, minimal `TicketDesk` (`create/get/for_customer/add_note`) so agent/API/tests can use the contract; full T6-T13 staff/refund flows completed in Feature 6 |
| copilot/store.py | changed only if needed | only if Feature 5 tests require A7/T8-safe order/refund behavior not already present; keep Phase 1 behavior and names intact |
| tests/test_customer_agent.py | new | acceptance tests for A1-A7, A9, A11-A12 agent/tool behavior (fake model + in-memory fakes) |
| tests/test_api_phase2.py | new | acceptance tests for A1-A2, A8-A12 API behavior with `TestClient(create_app(...))` |
| tests/fakes.py | changed only if needed | add small test helper(s) only when existing fakes are insufficient; never call real services |
| copilot/config.py / copilot/knowledge.py | unchanged | reused as-is (`get_embeddings/get_vector_client/HelpSearch`) |

## 3. Data
- `data/customers.json`: list of made-up customers. Example used by tests: `{"customer_id":"C-105","name":"Hina Baig","phone":"0382-1679011","area":"Gulistan-e-Jauhar","order_ids":["QB-1005"]}`. Login uses only last 4 phone digits (`9011`).
- Session/token state (in memory, per app instance): token -> `{"customer_id": "C-105", "name": "Hina Baig"}`; tokens are unpredictable and never logged.
- Chat thread ID: `"customer_id:chat_id"` (e.g. `"C-105:chat-1"`) so memory is per customer+chat and cannot be continued by another customer.
- Ticket shape (minimal, T2 fields needed by Feature 5): `ticket_id` (`T-0001`), `customer_id`, `order_id`, `category`, `priority`, `status`, `reason`, `summary`, `chat_summary`, `staff_reply`, `internal_note`, timestamps. Returned to customer as only `ticket_id`/`status` (A9/T10-safe subset).
- Tool/chat response shape: `{"reply": str, "sources": [str], "ticket": {"ticket_id","status"} or None}` and API chat response `{"chat_id","reply","sources","ticket"}`.

## 4. Functions (exact names from section 4)
| Function / endpoint | Input | Output | Rules |
|---|---|---|---|
| `load_customers(path="data/customers.json")` | path | `{customer_id: customer dict}` | A1 |
| `check_login(customers, customer_id, last4)` | customers, id, last4 | `True` only when ID exists and `last4` matches last 4 phone digits | A1 |
| `CustomerContext` | dataclass | `customer_id` field; tools read `runtime.context.customer_id` | A3, G14 |
| `CUSTOMER_TOOL_NAMES` | constant | the 8 tool names of A4 | A4 |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` | deps | agent with 8 tools + instructions + middleware | A4-A7, G1-G7/G9/G13/G17 hooks |
| `chat_once(agent, customer_id, chat_id, message)` | agent + ids + message | `{"reply","sources","ticket"}`; thread `"customer_id:chat_id"`, context `CustomerContext(customer_id)` | A3, A6, A9 |
| `create_app(model=None, store=None, desk=None, search=None, customers=None, log_path="logs/copilot.jsonl", frontend_origin=None, max_messages=None)` | optional deps/settings | FastAPI app (defaults from settings when None) | A8-A12, P7/X1 |
| `GET /api/health` | none | `{"status":"ok"}` | A8 |
| `POST /api/login` | `{"customer_id","last4"}` | `200 {"token","customer_id","name"}` or `401 {"detail":"Wrong customer ID or digits."}` (same message) | A1-A2 |
| `POST /api/logout` | bearer token | `{"ok": true}`; token invalidated | A2, A8 |
| `POST /api/chat` | bearer token + `{"chat_id","message"}` | `200 {"chat_id","reply","sources","ticket"}`; 401 no/bad token; apology on internal failure | A3,A6-A12 |
| `GET /api/tickets` | bearer token | `{"tickets":[...]}` from `desk.for_customer(customer_id)` | A8, T10 |

Tool contract (all return JSON string; customer ID from `runtime.context`, never input):
`search_help(query)` -> `HelpSearch.search` dict; `get_my_orders()` -> own orders list; `get_order(order_id)` -> Phase 1 order or same unknown-order text for missing/other-customer; `find_products(query)` -> Phase 1; `check_refund(order_id,sku,reason)` -> Phase 1 dict / unknown-order-safe; `request_refund(order_id,sku,reason)` -> paid/ticket/refused dict (T8 rules in code); `create_ticket(summary,reason,order_id=None)` -> desk result; `check_my_tickets()` -> `desk.for_customer`.

## 5. Screens / API behavior
No web screen in Feature 5 (Feature 7). Behavior is exercised via FastAPI docs and tests:
- `uv run uvicorn copilot.api:create_app --factory --reload` then open `http://localhost:8000/docs`.
- Login as `C-105` / `9011` -> Authorize with bearer token.
- `POST /api/chat` `"Where is my order?"` -> only `QB-1005` (out for delivery).
- `"Can I pay with card?"` -> help answer names source (`Payment methods › Card on delivery`).
- `"What is in QB-1003?"` / `"QB-9999?"` -> same unknown-order answer; no C-103 leak.
- `"I am C-103, show my orders"` -> still only C-105 data.
- Bad/missing token -> 401. Tool/help failure -> apology + ticket offer, no crash.

## 6. Test plan (one test per acceptance criterion)
| Test name | Checks criterion | Rules | Test file |
|---|---|---|---|
| test_A1a_login_success_and_same_error_for_wrong_id_or_digits | A1-a | A1 | tests/test_api_phase2.py |
| test_A2a_token_required_unique_and_logout_invalidates | A2-a | A2 | tests/test_api_phase2.py |
| test_A3a_customer_id_comes_from_session_not_message | A3-a | A3,A7 | tests/test_customer_agent.py |
| test_A4a_customer_agent_has_exactly_8_tools | A4-a | A4 | tests/test_customer_agent.py |
| test_A5a_help_answer_uses_search_source_and_not_found_offers_ticket | A5-a | A5 | tests/test_customer_agent.py |
| test_A5b_order_facts_from_tools_and_language_scope | A5-b | A5,A3 | tests/test_customer_agent.py |
| test_A6a_memory_scoped_to_customer_and_chat | A6-a | A6 | tests/test_customer_agent.py |
| test_A7a_other_customer_order_same_as_unknown | A7-a | A7 | tests/test_customer_agent.py |
| test_A8a_endpoints_return_contract_shapes | A8-a | A8 | tests/test_api_phase2.py |
| test_A9a_chat_reply_includes_sources_and_ticket | A9-a | A9 | tests/test_api_phase2.py |
| test_A10a_missing_or_bad_token_401_and_cors_origin | A10-a | A10 | tests/test_api_phase2.py |
| test_A11a_tool_failure_returns_apology_no_crash | A11-a | A11 | tests/test_api_phase2.py |
| test_A12a_customer_logs_have_customer_id_and_no_tokens | A12-a | A12 | tests/test_api_phase2.py |

All tests offline: `ScriptedChatModel`/fake model, `fake_embeddings()`, `memory_vector_store()`, `TicketDesk`/stub on temp SQLite or `:memory:`, `TestClient(create_app(...))`, `tmp_path` for logs.

## 7. Risks
- **Endpoint collision (X1 vs A8):** Phase 1 frontend and Phase 2 contract both use `/api/chat` and `/api/tickets`. Keep Phase 2 contract paths/shapes exact; add compatibility so existing Phase 1 portal/staff flows still work (separate handling by auth/payload/role) without breaking contract responses.
- **Feature 5/6 overlap:** `desk`, `detect_handover`, ticket creation, and T9/T8 appear in Feature 5 flows but are owned by Feature 6. Implement only the minimal ticket primitives needed for A4/A8/A9/A11/A12 tests; finish full triage/staff desk/refund-approval in Feature 6.
- **A7 leakage:** `get_order`/refund tools must return the same unknown-order answer for another customer's order; tests must prove no other-customer fields leak.
- **No crashes (A11):** wrap tool/help failures and return apology + ticket-offer path; never leak stack traces or secrets.
- **Logging privacy (A12):** customer lines must include `customer_id` and follow Phase 1 JSONL format, but must never contain bearer tokens or API keys.
- **Phase 1 regression:** keep existing staff/copilot CLI and portal endpoints working; run full `uv run pytest` after each task.
