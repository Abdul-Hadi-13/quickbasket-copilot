# Spec: Tickets, handover and staff desk

- Feature: 06 Tickets, handover and staff desk (Phase 2, Feature 6)
- Status: Checked


> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
<!-- Why do we need this feature, and who uses it? 2 or 3 lines. -->
QuickBasket's customer assistant must hand problems to the support team in a safe, trackable way when it cannot solve them by itself. This feature adds saved tickets, automatic handover rules, code-decided customer refunds, and a staff desk so staff can review tickets and refund requests without losing data after restart.

## 2. User stories
<!-- As a (user), I want (action), so that (reason). -->
- As a customer, I want my problem handed to support when the assistant cannot safely solve it, so that a real person can follow up.
- As a customer, I want a small eligible refund to be paid right away and a large eligible refund to become a review ticket, so that simple cases are fast and larger money cases are checked by staff.
- As a customer, I want to see my own ticket number and status, so that I know my issue was recorded.
- As a support staff member, I want to see, reply to, update, and resolve tickets from the terminal, so that I can handle handovers consistently.
- As a support lead, I want tickets and refunds saved in the database file, so that records are still there after the program closes.

## 3. Rules
<!-- Use the numbers from CLIENT-BRIEF.md. Write each rule in your own words. -->
- T1: Tickets and refunds are saved in the SQLite database file named in settings, so they remain after the program closes.
- T2: Each ticket stores: ticket number (`T-0001` style), customer ID, optional order ID, category (R16), priority (R16), status, reason, summary (1-200 characters), a short chat summary with personal data hidden (max 500 characters), created time, updated time, staff reply, and internal note. A refund ticket also stores the item SKU and refund amount.
- T3: Ticket status changes are allowed only as: `open` -> `in_progress` / `waiting_on_customer` / `resolved`; `in_progress` -> `waiting_on_customer` / `resolved`; `waiting_on_customer` -> `in_progress` / `resolved`; `resolved` -> `closed` / `in_progress`; `closed` -> nothing (final).
- T4: A ticket is created for these handover reasons/priorities: `not_found` when help search is not found and customer still needs an answer (normal); `asked_for_human` when customer asks for a person (normal); `refund_review` when a refund over Rs 1,000 passes every refund rule (high); `safety` when the message has a safety word (urgent); `legal` when the message has a legal/public-complaint word (high); `chat_flagged` when 3 messages are blocked in one chat (high); `tool_error` when a tool/help center breaks (normal).
- T5: "Asked for a person" means the message contains any of these (case/extra spaces do not matter): human, real person, talk to someone, talk to a person, customer care, manager, agent se baat, insaan se baat, kisi se baat, banday se baat.
- T6: Every new ticket is triaged (R19-R23): category, priority, language, order ID, summary, and whether a human must handle it. The higher priority from the handover reason (T4) and triage is kept. If triage fails, the ticket is still created using the reason's default priority/category-safe fallback (a ticket is never lost because of triage).
- T7: A customer can have at most one open ticket per order. If there is no order, at most one open ticket per reason. A second handover about the same thing adds a note to that existing open ticket and returns the same ticket number.
- T8: `request_refund` checks every refund rule (R7-R13) for the customer's own order. Not eligible: refused with reason and nothing created. Eligible and Rs 1,000 or less: paid at once with a refund number (R14). Eligible and over Rs 1,000: nothing paid; a refund-review ticket (`refund_review`) is created for staff.
- T9: When a ticket is created, the reply gives the ticket number and status and says "Our team replies within 24 hours."
- T10: Customers can see only their own tickets with only safe fields: ticket number, status, summary, order ID, and staff reply. Never internal notes and never other customers' tickets.
- T11: Staff can, from the terminal: list open tickets (urgent first, then oldest first), open one ticket with all details, reply to a ticket (status becomes `waiting_on_customer`), change a ticket status (T3), and approve or reject (with reason) a refund ticket. Approving checks every refund rule again (R14) before paying. If no longer eligible, nothing is paid and the reason is shown.
- T12: New log events are recorded: `ticket_created`, `ticket_updated`, `escalated` (with reason), `refund_paid`, `refund_ticket`.
- T13: Customers can never approve refunds or change a ticket's status.
- X2: In the customer assistant, no staff waits inside chat. Small refunds (Rs 1,000 or less) are paid automatically by code when every refund rule passes. Bigger refunds become refund-review tickets for staff. The Phase 1 staff copilot still asks staff for every refund.
- X3: Tickets and refunds are saved in a database file and remain after the program closes. This also means a refunded item line cannot be refunded again after restart (R13).
- X4: Ticket triage (R19-R23) is required for every customer ticket (not a bonus). Triage failure must not prevent ticket creation.

## 4. Acceptance criteria
<!-- At least one for every rule. Use Given / When / Then with real numbers. Each one becomes a test. -->
- T1-a: Given a ticket desk uses a SQLite database file path from settings, when ticket T-0001 is created and the desk is opened again from the same file, then ticket T-0001 is still present with the same saved details.
- T2-a: Given customer C-103 creates a refund-review ticket for order QB-1003 with summary "Kettle not working, refund requested" and refund SKU `E-401` amount `6500`, when the ticket is stored, then it has ticket number `T-0001`, customer `C-103`, order `QB-1003`, category `refund` (or triaged category), priority `high`, status `open`, reason `refund_review`, that summary (1-200 chars), a chat summary (max 500 chars, personal data hidden), created/updated times, empty/no staff reply, internal note field, SKU `E-401`, and amount `6500`.
- T3-a: Given ticket T-0001 is `open`, when staff changes status to `in_progress` then `waiting_on_customer` then `resolved` then `closed`, then each allowed move succeeds; when staff tries to move closed T-0001 to `in_progress`, then it is rejected with a clear error and status stays `closed`.
- T4-a: Given customer C-103 sends "I want to talk to a real person", when handover is evaluated, then the reason is `asked_for_human` with normal priority and a ticket is created.
- T4-b: Given customer C-101 sends a message that triggers a help-center/tool failure during chat handling, when the assistant cannot complete the help action, then a `tool_error` ticket (normal) path is offered/recorded and the customer gets a safe apology (no crash).
- T5-a: Given messages "I want to talk to a real person", "AGENT SE BAAT KARO", and "  kisi   se   baat  ", when handover detection runs, then each is recognized as asking for a person (`asked_for_human`).
- T6-a: Given a new ticket is created from message "The kettle gave a shock and smoke came out" for customer C-103, when triage runs, then the ticket is marked urgent/safety-relevant (human needed) and keeps the higher priority (`urgent`).
- T6-b: Given triage fails for a normal `asked_for_human` handover, when the ticket is created, then the ticket is still saved with reason `asked_for_human` and default priority `normal` (not lost).
- T7-a: Given customer C-103 already has an open ticket for the same issue/order context, when C-103 says "I want to talk to a real person" again for the same issue, then no second open ticket is created, a note is added to the existing ticket, and the same ticket number is returned.
- T8-a: Given customer C-101 is logged in and order QB-1001 (delivered 2026-12-20, today 2026-12-21) contains F-102 Fresh milk 1 litre qty 2 at Rs 260 (line Rs 520), when C-101 requests a refund for F-102 with reason expired/spoiled-equivalent valid reason, then the refund is eligible and paid at once (<= Rs 1000) with a refund number and amount Rs 520, and no refund ticket is created.
- T8-b: Given customer C-103 is logged in and order QB-1003 (delivered 2026-12-14, today 2026-12-21) contains E-401 Electric kettle qty 1 at Rs 6500, when C-103 requests a refund for E-401 because it is not working, then every refund rule passes but amount is over Rs 1000, so no money is paid and a `refund_review` ticket is created with amount Rs 6500 and high priority.
- T8-c: Given customer C-103 requests a refund for an order/item that is not eligible (or not their order), when `request_refund` runs, then it is refused with the reason (or treated as unknown for another customer's order), no refund is paid, and no refund ticket is created.
- T9-a: Given a handover ticket is created during chat, when the assistant replies, then the reply includes the ticket number, the ticket status, and the text "Our team replies within 24 hours."
- T10-a: Given C-101 has tickets and C-103 has ticket T-0001 with an internal note, when C-103 lists their tickets, then they see only their own tickets with ticket number, status, summary, order ID, and staff reply; they do not see internal notes or C-101 tickets.
- T11-a: Given open tickets include an urgent safety ticket and older normal tickets, when staff lists open tickets, then urgent tickets appear first and tickets of the same priority appear oldest first.
- T11-b: Given C-103's refund-review ticket T-0001 for QB-1003/E-401 (Rs 6500, eligible) is open, when staff approves it in the staff desk, then refund rules are checked again, the refund is paid, the ticket is resolved, and the result shows the refund was paid.
- T11-c: Given a refund-review ticket is no longer eligible at approval time (for example item already refunded), when staff approves it, then nothing is paid, the ticket is not marked as paid, and a clear reason is shown.
- T11-d: Given an open ticket, when staff replies with "We are checking this now", then the staff reply is saved and status becomes `waiting_on_customer`; when staff rejects a refund ticket with reason "Used item", then the reason is saved as staff reply and ticket becomes `resolved`.
- T12-a: Given a ticket is created, updated, escalated, or a refund is paid or turned into a refund ticket, when the action completes, then a matching JSON log event is written (`ticket_created`, `ticket_updated`, `escalated`, `refund_paid`, or `refund_ticket`) with the required keys.
- T13-a: Given a logged-in customer uses the customer chat/API, when they ask to approve a refund or change ticket status, then there is no customer tool/action that approves refunds or changes ticket status; only staff desk actions perform those changes.
- X2-a: Given a logged-in customer is using the customer assistant, when a refund is Rs 520 and eligible, then the system pays it automatically in code with no staff waiting in chat; when a refund is Rs 6500 and eligible, then it creates a refund-review ticket for staff instead of paying.
- X3-a: Given a ticket and a refund were saved in the configured SQLite database file, when the backend/store/ticket desk is restarted using the same file, then the ticket and refund records are still available and the same refunded item line cannot be refunded again.
- X4-a: Given a handover creates a ticket, when triage is available, then triage output is applied; when triage raises an error, then ticket creation still succeeds using reason defaults.

## 5. Edge cases
<!-- Unusual inputs or situations, and what should happen. -->
- Duplicate handover for same customer+order while a ticket is open: reuse the existing open ticket, add a note, return same ticket number (`existing` true).
- Duplicate handover with no order but same reason (e.g. asked for a person twice): reuse existing open ticket for that customer+reason, add note, same ticket.
- Handover message contains both safety and legal words: safety is detected first (highest-risk reason priority path).
- Refund amount is exactly Rs 1000 and eligible: pay at once (small refund <= 1000).
- Refund amount is Rs 1001 and eligible: create refund-review ticket, do not pay.
- Request refund for another customer's order: behave like unknown/not found (A7); no refund, no ticket leak.
- Ticket summary is empty or over 200 chars: reject creation with clear error.
- Invalid status move (e.g. closed -> in_progress): reject with clear error, no status change.
- Approving a refund ticket after item was already refunded / no longer eligible: pay nothing; return/show clear error.
- Triage service/model fails: ticket still created with safe defaults.
- Chat summary may include personal data from message: store only masked/trimmed summary (max 500 chars).

## 6. Not included
- Customer web chat UI (Feature 7).
- New guardrail limits G13-G18 beyond what Feature 6 needs for ticket/refund correctness (Feature 8), except preserving existing guardrails.
- Real payments, SMS/WhatsApp/email, real sign-up/password reset.
- Staff web page (bonus).
- Hybrid search, streaming, deployment, LangSmith (bonus).

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Where are tickets/refunds stored? | In a SQLite database file named in settings; they must still be there after program closes (T1, X3). |
| When is a refund paid automatically vs sent to staff? | Eligible refund Rs 1,000 or less is paid at once by code. Eligible refund over Rs 1,000 becomes a `refund_review` ticket for staff (T8, X2). |
| What happens when customer asks for a human twice? | One open ticket per issue: second handover adds a note and returns the same ticket number (T7). |
| Which handover reasons/priorities apply? | Use T4 table (`not_found/asked_for_human/refund_review/safety/legal/chat_flagged/tool_error`) and keep higher of T4/triage priority (T4, T6). |
| What can customers see about tickets? | Only their own ticket number, status, summary, order ID, staff reply; never internal notes or other customers (T10, T13). |
| What must staff desk support? | List open tickets (urgent first, then oldest), open ticket, reply, change status by T3, approve/reject refund ticket with reason; approve re-checks refund rules (T11). |

## 8. Change log
- v1 (2026-12-23): first draft for Phase 2 Feature 6 (T1-T13, X2-X4).
