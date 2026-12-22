# Plan: Backend API and database persistence

- Spec: specs/05-backend-api/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build a FastAPI application in `copilot/api.py` via a `create_app(model=None, store=None, repo=None, log_path=...)` factory so unit tests can inject `FakeChatModel` and `tmp_path` without touching `.env` or the network. Add `copilot/db.py` with a repository interface that uses Neon PostgreSQL (`psycopg`) when `DATABASE_URL` is set, and falls back to an in-memory repository when `DATABASE_URL` is unset. Keep all existing `copilot/store.py` and `copilot/agent.py` contracts unchanged.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| pyproject.toml | changed | Add `fastapi`, `uvicorn`, `psycopg[binary]`, and dev `httpx` |
| .env.example | changed | Document optional `DATABASE_URL` for Neon PostgreSQL |
| copilot/db.py | new | `InMemoryRepository` and `NeonRepository` for chats, messages, tickets, refunds, and pending approvals |
| copilot/api.py | new | FastAPI app with `/chat`, `/approve`, `/tickets`, `/refunds`, `/logs/summary`, `/approvals`, `/conversations`, `/conversations/{thread_id}` |
| tests/test_api.py | new | Offline FastAPI `TestClient` tests using `FakeChatModel` |

## 3. Data
Tables (in Neon PostgreSQL) / dicts (in memory):
```python
conversations: {thread_id, status, order_ids, updated_at}
messages:      {id, thread_id, role, content_masked, created_at}
pending_approvals: {thread_id, tool_name, order_id, sku, reason, amount, raw_interrupt}
tickets:       {ticket_id, summary, category, priority, order_id, created_at}
refunds:       {refund_id, order_id, sku, reason, amount, created_at}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `create_app(...)` | optional model, store, repo, log_path | `FastAPI` instance | B1–B6 |
| `POST /chat` | `{thread_id, message}` | `{thread_id, status, reply, approval?}` | B1, B6 |
| `POST /approve` | `{thread_id, decision, reason}` | `{thread_id, status, reply}` | B2, B6 |
| `GET /tickets` | none | `{"tickets": [...]}` | B3 |
| `GET /refunds` | none | `{"refunds": [...]}` | B3 |
| `GET /logs/summary` | none | log summary dict | B3 |
| `GET /approvals` | none | `{"approvals": [...]}` | B4 |
| `GET /conversations` | none | `{"conversations": [...]}` | B4 |
| `GET /conversations/{thread_id}` | `thread_id` | `{thread_id, messages, order_ids, status}` | B4, B6 |

## 5. Screens
FastAPI interactive OpenAPI docs at `/docs` (HTML portals are in Feature 06).

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| test_B1a_chat_returns_reply_and_persists_messages | B1-a | tests/test_api.py |
| test_B1b_chat_blocks_jailbreak_before_model | B1-b | tests/test_api.py |
| test_B1c_chat_pauses_for_refund_approval | B1-c | tests/test_api.py |
| test_B2a_approve_executes_refund_and_logs_decision | B2-a | tests/test_api.py |
| test_B2b_reject_refund_does_not_pay_and_logs_decision | B2-b | tests/test_api.py |
| test_B3a_tickets_refunds_and_logs_summary_endpoints | B3-a | tests/test_api.py |
| test_B4a_staff_portal_approvals_and_conversations | B4-a | tests/test_api.py |
| test_B5a_offline_in_memory_repo_without_database_url | B5-a | tests/test_api.py |

## 7. Risks
- Importing `copilot/api.py` in tests or Vercel must not call `get_model()` at import time; resolve the model lazily on first request when `model is None`.
- Syncing `Store` tickets/refunds with `NeonRepository`: after each `/chat` or `/approve` turn, persist any newly created tickets/refunds to the repository so restarts never lose state.
