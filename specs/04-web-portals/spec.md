# Spec: Web Portals and Vercel Deployment

- Feature: 04 Web Portals (Customer + Staff) and Vercel config
- Status: Draft

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket needs simple web screens so customers can get support and staff can manage support operations without using the terminal. This bonus adds a Customer Portal, a Staff Portal, and deployment configuration so the whole project can be deployed on Vercel (with a Render fallback for the backend if serverless limits cause issues).

## 2. User stories
- As a customer, I want a chat page where I can ask about orders, products, delivery, and refunds in English or Roman Urdu, so that I can get quick help.
- As a customer, I want to see when a refund needs staff approval, so that I understand why money has not moved yet.
- As a staff member, I want a staff portal where I can chat, approve/reject pending refunds with a reason, and see orders/products/tickets/refunds/logs, so that I can handle support from one place.
- As a developer, I want Vercel deployment config and environment setup, so that the project can be deployed online.

## 3. Rules
- WP1: Customer Portal provides a chat interface that sends messages to the existing guarded copilot and shows replies. It shows tool/activity status while waiting and shows the final reply after completion.
- WP2: Customer Portal supports English + Roman Urdu labels/messages (UI text can be bilingual/simple). It must not expose secrets, API keys, or raw masked-personal-data beyond what the copilot safely returns.
- WP3: Staff Portal provides the same chat capability plus refund-approval controls. When the copilot pauses for `issue_refund` approval, staff can see refund details (order, item/SKU, reason, amount) and submit approve/reject with reason.
- WP4: Staff Portal shows operational data: log summary, recent log lines, tickets, refunds, and allows order lookup and product search.
- WP5: Portals use the existing business rules and guardrails (R1-R18, R24-R29, G1-G10). No refund is issued without staff decision; store rules still re-check refunds in code.
- WP6: Backend API exposes only needed endpoints for chat/approval/logs/store views and keeps CORS/config safe for local and Vercel use.
- WP7: Vercel config is included for deploying the project. Environment variables (`GOOGLE_API_KEY`, `MODEL`, `STORE_TODAY`, `REQUESTS_PER_MINUTE`) are configured in deployment settings, never committed.
- WP8: The system remains runnable locally (`uv` backend + frontend dev server). If Vercel serverless state resets, the README must note the limitation and Render fallback for backend.

## 4. Acceptance criteria
- WP1-a: Given a customer opens the Customer Portal, when they send "Where is my order QB-1005?", then they see a final copilot reply and no crash.
- WP1-b: Given the copilot needs a refund approval, when customer requests a refund, then UI shows "approval required / staff ki manzoori zaroori hai" and does not show refund as paid.
- WP3-a: Given a pending refund interrupt, when staff clicks approve and gives reason, then refund is recorded and chat returns a confirmation reply.
- WP3-b: Given a pending refund interrupt, when staff clicks reject and gives reason, then no refund is recorded and chat returns a polite rejection reply.
- WP4-a: Given staff opens logs/tickets/refunds panels, when data exists, then summary counts, recent log lines, tickets, and refunds are visible.
- WP4-b: Given staff searches an order/product, when they submit a query, then masked order details or product results are shown.
- WP6-a: Given the API is running, when `/api/health` is called, then it returns ok status.
- WP7-a: Given Vercel config is present, when deployed with required env vars, then frontend loads and `/api/health` responds.
- WP8-a: Given local dev commands, when run, then backend and frontend start and chat works.

## 5. Edge cases
- Serverless cold start resets in-memory store/chat state; approval resume may fail after reset (must show friendly error).
- Tool/model errors must show a friendly message and keep UI usable.
- Empty/blocked messages return the safe blocked reply.
- Log file missing: summary shows zeros.
- Duplicate approve/reject submit should be prevented by disabling buttons while request is in flight.

## 6. Not included
- Real WhatsApp/SMS/app integration.
- Real payment processing.
- Database persistence (tickets/refunds stay in-memory in this version).
- Authentication/multi-user roles beyond separate portal pages.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Portals needed? | Both Customer Portal and Staff Portal. |
| Staff portal scope? | Everything about client/support operations (chat, approvals, orders/products, tickets, refunds, logs). |
| Stack? | FastAPI backend, React+Vite frontend (recommended). |
| Deployment? | Deploy whole project on Vercel; if backend issues happen, fallback to Render for backend. |
| UI language? | English + Roman Urdu labels/messages. |
| Existing code? | None; build from scratch. |

## 8. Change log
- v1 (2026-12-19): first version
