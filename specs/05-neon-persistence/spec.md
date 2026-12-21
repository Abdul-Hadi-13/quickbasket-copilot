# Spec: Persistent Neon Storage for the Web Portals

- Feature: 05 Neon persistence
- Status: Done

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
The web portals currently keep chat approvals, tickets, refunds, and conversation state only in the server process. On a serverless cold start that state disappears, so a staff member can see a pending refund that can no longer be resumed. This feature connects the portals to the optional persistent repository already present in the project, so data and chat state survive restarts when a database URL is configured. Without a database URL, local development and tests must keep working exactly as before.

## 2. User stories
- As a staff member, I want a refund approval to remain resumable after the backend restarts, so that I do not tell a customer a request failed when it did not.
- As a staff member, I want tickets, refunds, and conversation history to stay visible after a restart, so that support work is not lost.
- As a developer, I want one configuration switch to turn persistence on, so that local development needs no database and production can use Neon.
- As a developer, I want frontend code and existing offline tests to remain unchanged, so that this is a backend-only improvement.

## 3. Rules
- NP1: A configured database URL selects persistent storage; an absent URL keeps the current offline behavior.
- NP2: Pending refund approvals, tickets, refunds, and conversation/message records are written to, and read back from, the repository.
- NP3: The agent's chat checkpoint is persisted too, so a staff decision after a restart still resumes the original guarded run (including human approval and guardrails).
- NP4: No new package is needed; the existing dependencies and repository abstraction are used.
- NP5: Existing business rules, guardrails, API shapes, and frontend remain unchanged.
- NP6: Tests never use the real model, the network, or a real database; they use the offline repository and fake model.
- NP7: No secret value is written to source, docs, tests, or logs. The connection string is supplied only through the environment.

## 4. Acceptance criteria
- NP1-a: Given no database URL, when the API starts, then it uses offline storage and all existing tests pass.
- NP1-b: Given a database URL, when the runtime is created, then it uses the persistent repository for approvals and operational records.
- NP2-a: Given a pending refund approval, when a new runtime instance is created with the same repository, then staff still sees the approval with order, SKU, reason, and amount.
- NP2-b: Given a recorded ticket and refund, when a new runtime instance is created with the same repository, then the staff ticket and refund lists still contain them.
- NP3-a: Given a pending approval, when the backend restarts and staff approves with a reason, then the guarded run resumes, the refund is recorded in the repository, and no approval is left pending.
- NP4-a: Given the checkpointer persistence, when the same thread is reused across runtime instances, then normal chat continues with its previous messages in memory.

## 5. Edge cases
- A repository may return an approval payload that contains values that cannot be serialized directly; only safe plain data is stored.
- Duplicate tickets/refunds with the same ID must not be inserted twice.
- If persistence storage is empty, startup behaves like a fresh runtime.
- A restart must not bypass refund rules: the store still re-checks eligibility before recording a refund.
- If the database is unreachable, startup fails clearly instead of silently losing data.

## 6. Not included
- Creating or provisioning the Neon database itself.
- Changing the UI, API contract, guardrails, or business rules.
- Multi-user accounts or per-staff permissions.
- Migrating historical JSON file data into the database.

## 7. Questions and client answers
| Question | Answer |
|---|---|
| Why is this needed? | Vercel serverless is stateless, so in-memory approvals and checkpoints reset on cold start. |
| Should local dev need a database? | No. Without `DATABASE_URL`, everything stays offline. |

## 8. Change log
- v1 (2026-12-19): first version
