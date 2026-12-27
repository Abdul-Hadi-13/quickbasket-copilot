# Spec: Phase 2 bonus features

- Feature: 09 Bonus (Phase 2, after Features 4-8)
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
After Features 4 to 8 are merged, QuickBasket wants six optional improvements: better help-center recall (hybrid search), priority reply-time targets with overdue tickets first, a password-protected staff web page for Phase 2 tickets and refunds, streaming replies in the customer web chat, optional LangSmith tracing, and deployment/CI configuration. Everything must preserve Phase 1, the Phase 2 contract, and all guardrails.

## 2. User stories
- As a customer, I want help answers found even when my wording is unusual, so that I get the right policy page.
- As a staff member, I want to see which tickets are overdue for their priority, so that urgent work is handled first.
- As a staff member, I want a web page to reply to tickets and approve or reject refunds, so that I do not need the terminal for daily work.
- As a customer, I want to see progress while the assistant works, so that the chat feels responsive without unsafe text flashing on screen.
- As a developer, I want optional tracing and an automated test check on every push, so that issues are easy to diagnose and regressions are caught early.

## 3. Rules
- B1 (Hybrid search): Keyword/lexical matching is combined with vector search over the same help-center chunks. Search still returns the 3 best chunks best-first with text, source, file and score; weak results still say "not found"; reachability failures still say so without crashing. No new package is required.
- B2 (Reply-time targets): Tickets have reply-time targets by priority: urgent 1 hour, high 4 hours, normal 24 hours, low 48 hours. Overdue tickets are shown before non-overdue tickets; within each group, higher priority and then older creation time come first (T11 order preserved when nothing is overdue).
- B3 (Staff web page): A web page protected by the staff password in settings lists Phase 2 tickets, lets staff reply, change status, and approve or reject refund tickets with a reason. Approving a refund re-checks every code refund rule (R14) before paying. Customers never see internal notes or other customers' tickets; the page contains no keys or secrets.
- B4 (Streaming web chat): The web chat shows progress while the assistant works and displays only screened, masked replies. All guardrails (G1-G7, G9, G13-G18) and the existing chat contract stay intact; the plain chat endpoint remains available.
- B5 (LangSmith tracing): Tracing is opt-in through backend environment settings only, off by default, and never logs keys, session tokens, or raw personal data. No new package is required.
- B6 (Deployment and CI): Configuration is provided to deploy the backend and the customer web chat online, plus an automated test check on push and pull request that passes without any API key. The actual online deployment is performed by the repository owner.

## 4. Acceptance criteria
- B1-a: Given a query whose exact keyword appears in one help page, when hybrid search runs with a stubbed embedder/Vector store, then that page is in the top 3 and every result still has `text`, `source`, `file`, `score` (same shape as K6); when the best score is below cutoff, `found` is False (K7).
- B2-a: Given tickets with different priorities and ages and an injectable clock, when `open_tickets()` is called, then every overdue ticket appears before every non-overdue ticket, and each ticket exposes its target hours, due time and overdue flag; with no overdue tickets the order is urgent, high, normal then oldest first (T11).
- B3-a: Given a staff token from the configured staff password, when the staff web page endpoints are used to list tickets, reply, change status, and approve/reject a refund, then ticket and refund state changes follow T3/T11/R14; without a valid staff token every endpoint returns 401, and public web files contain no secrets.
- B4-a: Given a logged-in customer sending a chat message through the streaming endpoint, when events are consumed, then progress and a final screened/masked reply are emitted, blocked/leaking/PII content is never streamed, G15/G16/G17 still apply, and the non-streaming chat endpoint returns the same contract shape as before.
- B5-a: Given no LangSmith key in the environment, when the app/config is loaded, then tracing is off and no tracing key appears in code, logs, or web files; when tracing settings are present, config enables tracing without hardcoding or printing keys.
- B6-a: Given the repository configuration and CI workflow, when tests are run with no API keys set, then pytest passes in CI, the deployment config points to the Phase 2 web chat and backend, and no secret value is committed.

## 5. Edge cases
- Hybrid search: empty query, unavailable index, keyword-only hit above cutoff, vector-only hit above cutoff, duplicate chunks from the same `file`.
- SLA: `low` priority target (48h) even if triage currently emits normal/high/urgent; timestamp formats with/without timezone; just-at-deadline is not overdue.
- Staff web page: reject requires a reason; approving a refund whose item is no longer eligible pays nothing and shows the reason (R14); closed tickets cannot be changed (T3); internal notes never sent to customers.
- Streaming: 21st message in 10 minutes returns 429; locked customer ID returns 429; client disconnect or streaming failure falls back to an apology without crash; no raw provider error/tokens leaked in events.
- Tracing: optional env vars absent in tests; no key in `.env.example` values, logs, or browser files.
- Deployment: Phase 1 portals and `/api/*` continue working; CI has no API-key dependency.

## 6. Not included
- Real payments, SMS, WhatsApp or email.
- Actual online deployment on Vercel/Render (owner action with their account).
- New chat model providers, new packages, or changes to the Phase 1/Phase 2 contract shapes.
- Weakening any guardrail to improve UX or eval scores.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| When is bonus work done? | Only after Features 4 to 8 are merged. |
| Which bonus items? | Streaming web chat, staff web page with password, online deployment, hybrid search, priority reply-time targets with overdue first, LangSmith tracing. |
| Who deploys online? | Client with their own Vercel/GitHub account; config and guide only. |

## 8. Change log
- v1 (2026-12-25): first draft for Phase 2 bonus B1-B6 after Features 4-8 merge.
