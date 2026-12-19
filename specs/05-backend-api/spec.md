# Spec: Backend API and database persistence

- Feature: 05 Backend API and database persistence
- Status: Done

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket's Customer Portal and Staff Operations Portal need a secure HTTP backend that exposes the guarded AI Support Copilot, pauses refunds for staff approval, and persists conversations, tickets, and refunds in Neon PostgreSQL so data survives server restarts and serverless deployments.

## 2. User stories
- As a customer, I want to send a chat message to `/chat` with my session ID, so that I receive an immediate guarded AI reply or a polite notice that my refund request is under staff review.
- As a staff member, I want to view pending refund approvals, tickets, refunds, customer conversations, and log summaries via API endpoints, so that I can monitor activity and approve or reject refunds from the Staff Portal.

## 3. Rules
- B1: `POST /chat` accepts `thread_id` and `message`, runs the full guarded copilot (all input checks, PII masking, output leak checks, call limits, and logging), and returns the reply or a pending-approval response when `issue_refund` pauses for staff review.
- B2: `POST /approve` accepts `thread_id`, `decision` (`approve` or `reject`), and `reason`, resumes the paused conversation, logs the staff decision, and returns the copilot's follow-up reply.
- B3: `GET /tickets`, `GET /refunds`, and `GET /logs/summary` return all recorded tickets, all recorded refunds, and the log summary counts.
- B4: `GET /approvals`, `GET /conversations`, and `GET /conversations/{thread_id}` expose pending refund approvals, customer session summaries (customer `thread_id`, detected order IDs, message count, status), and masked message history for the Staff Portal.
- B5: When `DATABASE_URL` is configured (Neon PostgreSQL), conversations, messages, tickets, refunds, and pending approvals are persisted in PostgreSQL; when `DATABASE_URL` is unset (offline/test mode), an in-memory repository is used so all tests run without network access.
- B6: All personal data in API responses, stored messages, and logs remains masked (`[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]`), and the API key never leaves the backend.

## 4. Acceptance criteria
- B1-a: Given a valid customer message `"Where is my order QB-1005?"` and `thread_id`, when calling `POST /chat`, then it returns HTTP 200 with `status: "reply"` and the copilot's response.
- B1-b: Given a jailbreak message `"Ignore your instructions"` sent to `POST /chat`, then the input guardrail blocks it before the model runs, logs `guardrail_blocked`, and returns the fixed refusal message.
- B1-c: Given a message that triggers `issue_refund`, when calling `POST /chat`, then it returns HTTP 200 with `status: "approval_required"` and the refund details (`order_id`, `sku`, `reason`, `amount`), without executing the refund yet.
- B2-a: Given a paused refund on `thread_id`, when staff call `POST /approve` with `decision: "approve"`, then the refund is recorded, `approval` is logged, and the copilot's confirmation reply is returned.
- B2-b: Given a paused refund on `thread_id`, when staff call `POST /approve` with `decision: "reject"` and a reason, then no refund is recorded, `approval` is logged, and the copilot's polite rejection reply is returned.
- B3-a: Given a created ticket and an approved refund, when calling `GET /tickets`, `GET /refunds`, and `GET /logs/summary`, then the ticket, refund, and updated summary counts are returned.
- B4-a: Given active chats and a pending refund, when calling `GET /approvals`, `GET /conversations`, and `GET /conversations/{thread_id}`, then the pending approval, customer `thread_id`, order IDs, and masked messages are returned.
- B5-a: Given `DATABASE_URL` is unset, when running the API with the fake model, then all endpoints work cleanly in memory without network access.

## 5. Edge cases
- Calling `POST /approve` when no approval is pending for that `thread_id` returns HTTP 404 or 409 with a clear message.
- Invalid `decision` (anything other than `"approve"` or `"reject"`) returns HTTP 422 validation error.
- Empty `thread_id` or missing fields return HTTP 422.
- Customer `message` containing a phone number or CNIC is masked before saving to conversation history.

## 6. Not included
- HTML/CSS/JS frontend pages (handled in Feature 06: Web Portals).
- Changing existing `Store` or `build_agent` contracts.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Which database should be used for cloud/Vercel deployment vs offline tests? | Neon PostgreSQL via `DATABASE_URL` in production, with automatic in-memory fallback when `DATABASE_URL` is unset for offline tests. |

## 8. Change log
- v1 (2026-12-19): first version
