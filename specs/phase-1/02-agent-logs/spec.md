# Spec: Support chat agent and logs

- Feature: 02 Support chat agent and logs
- Status: Done


> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket support staff need a terminal chat assistant that can answer customer questions using real store data and record what happened in each chat. This feature adds the AI chat agent and structured logs so support work is consistent, traceable, and debuggable, while keeping personal data out of logs.

## 2. User stories
- As a support agent, I want to chat with a copilot that looks up orders, finds products, checks refunds, issues refunds, and creates tickets, so that I can resolve common customer requests quickly.
- As a support agent, I want the copilot to remember earlier messages in the same chat but keep different chats separate, so that follow-up questions work without mixing customers.
- As a support agent, I want to see which tool the copilot is using while it works and get a clear final reply, so that I can trust what it is doing.
- As a support agent, I want every chat action written to a privacy-safe log and a summary I can view, so that I can review issues and count tool/refund/error activity.

## 3. Rules
- R24: The copilot provides exactly these 5 tools: `get_order` (looks up an order, R1-R4), `find_products` (searches products, R6), `check_refund` (checks refund eligibility and amount, R7-R13), `issue_refund` (pays a refund for one item line, R14), and `create_ticket` (creates a support ticket, R15-R17). In Feature 2, `issue_refund` is callable directly; staff-approval gating (G8) is added in Feature 3.
- R25: The copilot instructions include QuickBasket policies (`data/policies.md`) and behavior rules: use tools for every order fact and never invent one; check a refund before promising it; reply in the customer's language (English, Urdu, or Roman Urdu); talk only about QuickBasket; create a ticket when it cannot solve a problem.
- R26: The copilot remembers earlier messages in the same chat. Different chats share nothing. Staff can start a new chat at any time.
- R27: Staff chat with the copilot in the terminal. While it works, it shows which tools it is using. The final reply is shown only after the agent run finishes (Feature 3 adds the â€œafter all safety checks have runâ€ display guarantee). Typing `new` starts a new chat; typing `exit` ends the chat.
- R28: If a tool breaks (returns an error or raises an exception), the copilot apologizes, offers to create a ticket, and the chat continues. It never crashes.
- R29: The AI model is chosen in settings, never written in code. The API key is never in code, logs, or committed files.
- L1: All log records go into one log file as one line per event in JSON Lines format.
- L2: Every log line includes the time, a level (`INFO`, `WARNING`, or `ERROR`), the event name, and the chat ID when there is a chat.
- L3: The log supports these events with the required levels: `message_in` (INFO), `message_out` (INFO), `tool_call` (INFO), `approval` (INFO), `guardrail_blocked` (WARNING), `prompt_leak_blocked` (WARNING), `chat_flagged` (WARNING), `error` (ERROR). Feature 2 emits the chat/tool/error events it owns; guardrail/approval events are emitted by live agent/CLI flows in Feature 3, but the log format and summary support them in Feature 2.
- L4: Personal data is hidden in every log line (R5 labels). The API key is never logged. Logged message text is cut to at most 500 characters (and blocked-input text to at most 200 characters when that event is used).
- L5: For each tool call, the log records the tool name, its inputs, whether it worked, and how long it took.
- L6: Staff decisions are logged with approve/reject/auto decision and reason when an approval flow is used (Feature 3 emits approval events; Feature 2 log contract supports them).
- L7: A log summary counts messages in, messages out, tool calls, tool errors, blocked messages (`guardrail_blocked` + `prompt_leak_blocked`), refunds approved, refunds rejected, and errors.
- L8: Staff can see the summary and the last few log lines in an easy-to-read form from the terminal.

## 4. Acceptance criteria
- R24-a: Given the copilot is built, when its tool list is inspected, then it contains exactly `get_order`, `find_products`, `check_refund`, `issue_refund`, and `create_ticket`.
- R24-b: Given a delivered eligible order item, when the copilot is asked to issue that refund, then it can call `issue_refund` and return the refund result (no staff-approval gate in Feature 2).
- R25-a: Given a customer asks about an order, when the copilot answers, then it uses the order tool result for order facts instead of inventing order details.
- R25-b: Given a customer asks for a refund, when the copilot handles the request, then it checks refund eligibility before promising or issuing the refund.
- R25-c: Given a customer writes in Roman Urdu (or Urdu/English), when the copilot replies, then the reply is in the same language style.
- R25-d: Given a customer asks for something unrelated to QuickBasket, when the copilot replies, then it stays within QuickBasket support scope and does not answer the unrelated request as general assistance.
- R26-a: Given the same chat where the customer already mentioned an order, when they send a follow-up message that depends on earlier context, then the copilot uses the same chat memory to answer.
- R26-b: Given two different chat IDs, when each chat sends messages, then messages and memory from one chat are not visible in the other.
- R27-a: Given a staff member runs the chat command, when the copilot uses a tool, then the terminal shows a clear tool-use step (for example `...using get_order`) before the final reply.
- R27-b: Given a staff member types `new`, when the command is processed, then a fresh chat starts and the terminal confirms it (for example `Started a new chat.`).
- R27-c: Given a staff member types `exit`, when the command is processed, then the chat session ends cleanly.
- R28-a: Given a tool call fails with an error, when the copilot handles it, then it apologizes, offers to create a ticket, and the chat continues accepting another message.
- L1-a: Given log events are written, when the log file is read, then each event is a single valid JSON object on its own line.
- L2-a: Given any logged event, when the line is inspected, then it contains `time`, `level`, `event`, and includes `thread_id` for chat-related events.
- L3-a: Given a customer message and agent reply with a tool call, when the chat runs, then `message_in`, `tool_call`, and `message_out` events are logged with level `INFO`.
- L3-b: Given a tool or runtime failure, when the failure is handled, then an `error` event is logged with level `ERROR`.
- L3-c: Given guardrail/approval-style events are recorded through the log contract, when the lines are inspected, then `approval`, `guardrail_blocked`, `prompt_leak_blocked`, and `chat_flagged` use the required levels and fields (live emission is Feature 3).
- L4-a: Given a message containing personal data, when it is logged, then phone/CNIC/email/card values are masked with R5 labels and the raw sensitive values do not appear.
- L4-b: Given a long message, when `message_in` or `message_out` is logged, then stored message text is cut to at most 500 characters.
- L4-c: Given a blocked-input style event with long text, when it is logged, then stored text is cut to at most 200 characters.
- L5-a: Given a tool call, when its log line is inspected, then it includes `tool`, masked `args`, `ok`, and `ms`.
- L6-a: Given an approval decision record is logged, when the line is inspected, then it includes `tool`, `decision` (`approve`, `reject`, or `auto`), and `reason`.
- L7-a: Given a log file containing representative events, when the summary is computed, then it returns exactly `messages_in`, `messages_out`, `tool_calls`, `tool_errors`, `blocked`, `refunds_approved`, `refunds_rejected`, and `errors` with correct counts.
- L8-a: Given a log file with events, when staff run the logs summary command, then they see the summary counts in readable form.
- L8-b: Given a log file with events, when staff run the logs command for the last N lines, then they see the last N log entries in readable form.

## 5. Edge cases
- A tool raises an unexpected exception (not just a normal â€œnot foundâ€ result): the agent logs the error, replies politely, offers a ticket, and keeps the chat usable.
- A new chat is started after previous messages: the new `thread_id` has no prior memory.
- Logging receives nested args/results containing personal data: masking applies inside dicts/lists, not only top-level strings.
- `message_out`/`message_in` text longer than 500 characters is truncated in logs but the chat still works.
- The log file or its folder does not exist yet: logging creates needed folders and still writes the event.
- A missing log file is summarized: summary returns all-zero counts.
- An unknown log event is summarized: it does not break the summary and only known counters are affected.

## 6. Not included
- Guardrails G1-G4 (input blocking, jailbreak detection, 3-strikes flagging) â€” Feature 3.
- Prompt hardening/canary and leak blocking (G5, G6) â€” Feature 3.
- PII masking middleware before/after model (G7) â€” Feature 3 (store/note masking from Feature 1 remains).
- Human-in-the-loop approval gate for `issue_refund` (G8) â€” Feature 3.
- Model/tool call limits (G9) and evals (G11, G12) â€” Feature 3.
- Ticket triage command/model (`copilot.cli triage`, R19-R23) â€” Bonus after Features 1-3.
- Persisting tickets/refunds/logs beyond local files, real payments, or external messaging channels.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Feature 2 vs Feature 3 boundary? | Option A: implement R24-R29 and L1-L8 now; defer G1-G9 (input blocking, 3-strikes, G5 security/canary, G6 leak check, G7 PII middleware, G8 HITL approval, G9 limits) to Feature 3. |
| Should `issue_refund` require staff approval in Feature 2? | No. In Feature 2 it is callable directly as one of the 5 tools; gate with HITL + CLI staff approval (G8, L6) in Feature 3. |
| What should CLI tool display look like? | Clear and simple is fine (e.g. `...using get_order` or `tool: get_order(...)`) while working; print final reply only after run ends. |
| What does â€œnew chatâ€ mean? | Generate a fresh `thread_id` with in-memory checkpointer; print a short confirmation like `Started a new chat.` |
| Include `triage` CLI command in Feature 2? | No. Omit it; triage (R19-R23) is bonus after Features 1-3. |
| R27 wording with Feature 3 deferred? | Acceptable to show tool steps while working and print final reply after agent run finishes; note Feature 3 adds â€œafter all safety checks have runâ€ guarantee. |
| L3/L6 event coverage in Feature 2? | Test `log_event`/`summarize_logs` shapes now (including approval/guardrail event shapes and summary counters) by calling `log_event` directly in tests; leave live agent/CLI emission of `guardrail_blocked`, `prompt_leak_blocked`, `chat_flagged`, and `approval` to Feature 3. |

## 8. Change log
- v1 (2026-12-18): first version



