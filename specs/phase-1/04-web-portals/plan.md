# Plan: Web Portals and Vercel Deployment

- Spec: specs/04-web-portals/spec.md

## 1. Approach
Add a small FastAPI backend that reuses the existing `copilot/` package (no business-rule duplication). The backend will own an in-memory runtime (Store + agent + checkpointer + thread sessions) and expose JSON endpoints for chat, HITL approval resume, logs, tickets, refunds, order lookup, and product search. Add a React+Vite frontend with two pages: Customer Portal (`/`) and Staff Portal (`/staff`). Use bilingual English + Roman Urdu labels. Add Vercel config to serve frontend and Python API from the same project. Keep local run simple (`uvicorn` + `vite`).

## 2. Files
| File | New/changed | What it does |
|---|---|---|
| specs/04-web-portals/spec.md | new | WHAT/WHY |
| specs/04-web-portals/plan.md | new | HOW |
| specs/04-web-portals/tasks.md | new | Steps |
| api/index.py | new | FastAPI app (Vercel Python entry) |
| copilot/api.py | new | API app factory/helpers used by api/index.py and tests |
| copilot/runtime.py | new | In-memory session/runtime manager (store, agent, threads, pending approvals) |
| tests/test_api.py | new | API tests with fake model (no real network) |
| frontend/* | new | React+Vite Customer/Staff portals |
| vercel.json | new | Vercel routes/build config |
| requirements.txt | new | Python deps for Vercel install |
| pyproject.toml / uv.lock | changed | add fastapi/uvicorn |
| README.md | changed | run/deploy instructions |
| .gitignore | changed | ignore frontend build/node_modules |

## 3. Data / API
- `POST /api/chat` body `{ "message": "...", "thread_id": "...", "role": "customer|staff" }`
  - returns `{ thread_id, reply, pending_approval, tool_steps, blocked }`
- `POST /api/chat/resume` body `{ "thread_id": "...", "approve": true, "reason": "..." }`
  - resumes HITL interrupt and returns same shape
- `POST /api/chat/new` -> `{ thread_id }`
- `GET /api/health`
- `GET /api/logs/summary`
- `GET /api/logs?last=20`
- `GET /api/tickets`, `GET /api/refunds`
- `GET /api/orders/{order_id}`, `GET /api/products?q=milk`

Pending approval shape:
```json
{"tool":"issue_refund","order_id":"QB-1001","sku":"F-102","reason":"damaged","amount":520,"details":"..."}
```

## 4. Functions
| Function | Input | Output | Notes |
|---|---|---|---|
| `create_app(model=None, store=None, log_path="logs/copilot.jsonl")` | optional deps | FastAPI app | model injected for tests |
| `Runtime.start_chat(message, thread_id)` | msg/thread | result dict | runs agent, captures interrupt |
| `Runtime.resume_chat(thread_id, approve, reason)` | decision | result dict | resumes Command |
| `Runtime.get_summary()/get_logs()/get_tickets()/get_refunds()` | none | data | for staff portal |

## 5. Screens
- Customer Portal: header, chat box, message list, input, "New chat / Nayi chat", pending-approval notice.
- Staff Portal: chat + approval card (Approve/Reject + reason), orders lookup, products search, tickets table, refunds table, logs summary + last N lines.

## 6. Test plan
| Test | Criterion | File |
|---|---|---|
| `test_WP6a_health_endpoint` | WP6-a | tests/test_api.py |
| `test_WP1a_customer_chat_returns_reply` | WP1-a | tests/test_api.py |
| `test_WP3a_resume_approve_records_refund` | WP3-a | tests/test_api.py |
| `test_WP3b_resume_reject_does_not_record_refund` | WP3-b | tests/test_api.py |
| `test_WP4a_logs_tickets_refunds_visible` | WP4-a | tests/test_api.py |
| `test_WP4b_order_product_lookup_masked` | WP4-b | tests/test_api.py |

## 7. Risks
- Vercel serverless is stateless: in-memory memory/checkpointer may reset. Mitigate: friendly error on missing pending thread; document Render fallback.
- CORS/config mistakes. Mitigate: allow local Vite origin and same-origin deployment.
- Real model needed in deployed chat. Mitigate: clear env var docs.
- Do not leak secrets/PII. Mitigate: reuse existing agent/store/log masking.
