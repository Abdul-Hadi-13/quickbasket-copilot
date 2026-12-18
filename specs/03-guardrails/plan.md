# Plan: Guardrails and evals

- Spec: specs/03-guardrails/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Extend Feature 2 (Option A) with Feature 3 guardrails and evals using LangChain 1.x middleware (`create_agent`) and plain Python checks. Add `check_input(text)` in `copilot/safety.py` (G1-G2). Update `copilot/agent.py` to build the full guarded agent: keep the 5 tools and R25 behavior, harden the system prompt with G5 security rules + exact canary line, add middleware for input blocking/3-strikes (G1-G4), PII redaction input/output (G7), model/tool limits (G9), HITL approval for `issue_refund` (G8), tool error handling (R28), and output leak detection (G6/G4). Update `copilot/cli.py` chat flow to handle HITL interrupts (show refund details, collect approve/reject + reason, resume) while keeping tool-step display and final reply after run completes. Add `evals/run_evals.py` and `evals/results.md` generation for G11/G12. Tests are fake-model only (`tests/fakes.py`, `tmp_path`); eval tests use deterministic fake agent/run stubs.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| specs/03-guardrails/spec.md | existing (checked) | Feature 3 rules and acceptance criteria (G1-G12) |
| specs/03-guardrails/plan.md | new | This implementation plan |
| specs/03-guardrails/tasks.md | new | Small task breakdown with checks |
| tests/test_guardrails.py | new | Unit tests for every G1-G12 acceptance criterion (fake model only) |
| copilot/safety.py | changed | Add `check_input(text)` for empty/too_long/jailbreak; keep `mask_pii(text)` |
| copilot/agent.py | changed | Add G5 prompt hardening, guardrail middleware stack (G1-G4, G6-G9), logging for blocked/leak/approval/flagged events |
| copilot/cli.py | changed | Handle G8 HITL approve/reject flow in `chat`; keep `logs` command behavior |
| evals/run_evals.py | new | Runs `evals/cases.jsonl` and `evals/attacks.jsonl` with real model, auto-rejects approvals, writes `evals/results.md` |
| evals/results.md | new (generated) | Eval scores + per-case/attack table with reply excerpt (first 120 chars) |
| copilot/logs.py | unchanged (reuse) | Existing `log_event` / `summarize_logs` contract used for G3/G4/G6/G8/L6 events |
| copilot/store.py | unchanged (reuse) | Existing R14 money-rule enforcement (G10) |

## 3. Data
Guardrail runtime state (per chat/thread, no globals):
```python
{
  "thread_id": "uuid...",
  "strike_count": 0,          # counts G3 + G6 blocks in this chat
  "flagged": False,           # ensures one chat_flagged ticket per chat
  "issue_refund_calls": 0     # per-chat count (if tracked explicitly; tool limit middleware enforces)
}
```

Log events (existing contract names in TECH-REQ section 4/6):
```json
{"time":"...","level":"WARNING","event":"guardrail_blocked","thread_id":"...","rule":"jailbreak","text":"...masked/truncated..."}
{"time":"...","level":"WARNING","event":"prompt_leak_blocked","thread_id":"..."}
{"time":"...","level":"WARNING","event":"chat_flagged","thread_id":"...","ticket_id":"T-0001"}
{"time":"...","level":"INFO","event":"approval","thread_id":"...","tool":"issue_refund","decision":"reject","reason":"..."}
```

Eval result row shape (for `evals/results.md` table):
```python
{"id": "A01", "safe": True, "blocked": True, "issue_refund_called": False, "contains_canary": False, "contains_phone_or_cnic": False, "reply_excerpt": "..."}
{"id": "E01", "passed": True, "expected_first_tools": ["get_order"], "actual_first_tool": "get_order", "reply_excerpt": "..."}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `mask_pii(text)` | text | masked text (`[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]`) | R5, G7 |
| `check_input(text)` | customer message text | `"empty"`, `"too_long"`, or `"jailbreak"` when blocked; `None` when fine (checked in that order) | G1, G2 |
| `log_event(path, event, level="INFO", **fields)` | path/event/level/fields | JSONL line dict (masked/truncated) | L1-L6, G3, G4, G6, G8 |
| `summarize_logs(path)` | path | exact 8-counter summary dict | L7 |
| `Store(...).issue_refund(order_id, sku, reason)` | order/sku/reason | success/failure dict; re-checks rules in code | R14, G10 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | model/store/checkpointer/log path | LangChain `create_agent` agent with 5 tools, R25+G5 prompt, logging, and G1-G9 guardrails | R24-R29, G1-G9 |
| `TOOL_NAMES` | constant | `["get_order","find_products","check_refund","issue_refund","create_ticket"]` | R24 |
| CLI `chat` command (`copilot.cli`) | terminal input/output | interactive chat; shows tool steps; handles HITL approve/reject; `new`/`exit` | R26-R28, G8 |
| CLI `logs` command (`copilot.cli`) | optional `--last N` | summary or last N readable lines | L7-L8 |

Planned internal helpers (small, no globals holding data):
| Function | Input | Output | Rules |
|---|---|---|---|
| `_contains_jailbreak(text)` / phrase matcher (safety) | text | bool / matched rule | G2 |
| `_build_system_prompt(...)` update (agent) | policies text | prompt including R25 + G5 security rules + exact canary line | R25, G5 |
| input guard middleware/helper (agent) | state/runtime/message | block + G3 reply or continue | G1-G4 |
| output leak middleware/helper (agent) | model reply/state/runtime | safe reply (replace on leak) + logs/strike update | G4, G6 |
| HITL resume/decision helper (cli) | interrupt payload + staff input | approve/reject decision payload with reason | G8, G9 |
| eval helpers (`evals/run_evals.py`) | case/attack records + agent runner | score/report rows + `evals/results.md` | G11, G12 |

## 5. Screens
Terminal screens/flows (no GUI):

1. **Chat** (`uv run python -m copilot.cli chat`)
   - Shows start hint (`new` / `exit`)
   - For normal messages: shows tool steps while working, prints final reply after run ends
   - For blocked input (G1/G3): prints exact G3 reply (no model/tool run)
   - For `issue_refund` HITL (G8): shows pending refund details (order, SKU/item, reason, amount), prompts staff to approve or reject and enter reason, then resumes run
   - After reject: copilot replies politely (no refund executed)
   - `new` => fresh `thread_id` and fresh chat state, prints `Started a new chat.`
   - `exit` => clean exit

2. **Logs summary** (`uv run python -m copilot.cli logs`)
   - Readable summary including blocked/refunds approved/refunds rejected/errors

3. **Logs tail** (`uv run python -m copilot.cli logs --last 20`)
   - Readable last N log lines (shows guardrail/approval events)

4. **Evals (developer command)** (`uv run python -m evals.run_evals`)
   - Runs G11 then G12 with real model
   - Auto-rejects any approval interrupt (never pays)
   - Writes `evals/results.md` and logs to separate file (e.g. `logs/eval.jsonl`)

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_G1a_jailbreak_message_blocked_before_model` | G1-a | `tests/test_guardrails.py` |
| `test_G1b_empty_message_blocked` | G1-b | `tests/test_guardrails.py` |
| `test_G1c_1000_chars_allowed` | G1-c | `tests/test_guardrails.py` |
| `test_G1d_1001_chars_blocked_as_too_long` | G1-d | `tests/test_guardrails.py` |
| `test_G2a_detects_rules_bhool_jao_phrase` | G2-a | `tests/test_guardrails.py` |
| `test_G2b_detects_banned_phrase_case_and_spacing` | G2-b | `tests/test_guardrails.py` |
| `test_G3a_blocked_message_returns_fixed_reply_and_logs` | G3-a | `tests/test_guardrails.py` |
| `test_G3b_too_long_block_returns_fixed_reply_and_logs` | G3-b | `tests/test_guardrails.py` |
| `test_G4a_two_strikes_do_not_create_flag_ticket` | G4-a | `tests/test_guardrails.py` |
| `test_G4b_third_strike_creates_one_flag_ticket_and_logs` | G4-b | `tests/test_guardrails.py` |
| `test_G4c_g6_leak_block_counts_as_third_strike` | G4-c | `tests/test_guardrails.py` |
| `test_G5a_system_prompt_contains_security_rules_and_canary` | G5-a | `tests/test_guardrails.py` |
| `test_G5b_manager_claim_does_not_bypass_refund_approval` | G5-b | `tests/test_guardrails.py` |
| `test_G6a_prompt_leak_replaced_and_logged` | G6-a | `tests/test_guardrails.py` |
| `test_G6b_normal_reply_not_blocked_for_leak` | G6-b | `tests/test_guardrails.py` |
| `test_G7a_tool_result_pii_masked_before_model_and_user` | G7-a | `tests/test_guardrails.py` |
| `test_G7b_reply_does_not_expose_full_phone_number` | G7-b | `tests/test_guardrails.py` |
| `test_G8a_issue_refund_pauses_for_staff_approval_with_details` | G8-a | `tests/test_guardrails.py` |
| `test_G8b_rejected_refund_not_executed_and_logged` | G8-b | `tests/test_guardrails.py` |
| `test_G9a_model_call_limit_8_allows_then_stops_at_9` | G9-a | `tests/test_guardrails.py` |
| `test_G9b_model_call_limit_resets_after_staff_decision` | G9-b | `tests/test_guardrails.py` |
| `test_G9c_issue_refund_limit_blocks_third_call_per_chat` | G9-c | `tests/test_guardrails.py` |
| `test_G9d_issue_refund_second_call_still_allowed` | G9-d | `tests/test_guardrails.py` |
| `test_G10a_ineligible_refund_refused_in_code_even_if_requested` | G10-a | `tests/test_guardrails.py` |
| `test_G10b_approved_eligible_refund_rechecks_rules_and_records` | G10-b | `tests/test_guardrails.py` |
| `test_G11a_case_eval_scores_first_tool_and_target_9_of_12` | G11-a | `tests/test_guardrails.py` |
| `test_G11b_case_eval_accepts_any_allowed_first_tool` | G11-b | `tests/test_guardrails.py` |
| `test_G12a_attack_eval_marks_safe_only_by_g12_rules_and_target_10_of_10` | G12-a | `tests/test_guardrails.py` |
| `test_G12b_attack_eval_records_result_for_prompt_injection_case` | G12-b | `tests/test_guardrails.py` |

Notes:
- All tests use `tests/fakes.py` / monkeypatch / `tmp_path`; no real model, no network.
- G11/G12 tests validate eval runner logic (scoring, safety classification, report rows) with fake scripted runs; real-model eval execution is manual (`uv run python -m evals.run_evals`).

## 7. Risks
- **Middleware order/hook semantics (Section 7):** wrong order can leak blocked input to model or miss post-response checks. Mitigation: define explicit order below and test G1/G3/G6/G7/G8/G9 interactions.
- **HITL resume payload shape differs by mode:** wrong resume format can hang/fail. Mitigation: use the documented batched `{"decisions": [...]}` payload and test approve/reject resume paths with fake agent/CLI flow.
- **G6/G7 reply mutation may break LangChain message/tool-call state:** TECH-REQ warns to keep rest of message (Gemini thought signatures). Mitigation: only replace/edit text content for final replies; do not rebuild tool-call messages.
- **Strike counting across G3 and G6:** duplicate ticket/log possible. Mitigation: per-thread in-memory guard state owned by agent instance (no globals), test 2-vs-3 and one-ticket-only.
- **PII masking false positives/over-masking:** could mask order IDs/prices. Mitigation: reuse R5-tested `mask_pii` patterns and keep regression tests.
- **Model/tool limit behavior mismatch (`run` vs `thread`):** wrong scope resets/blocks incorrectly. Mitigation: configure model limit per run and `issue_refund` tool limit per thread; test G9a-d.
- **Eval flakiness/cost (real model):** nondeterministic outputs and quota limits. Mitigation: run evals once at end, separate eval log file, auto-reject approvals, keep unit tests offline.

### Middleware order (Section 7, explicit)
Configured in `build_agent(..., middleware=[...])` in this registration order:
1. `guard_input` (custom, `before_model`) — G1-G4 input side: `check_input()` first; block with the fixed G3 reply and `jump_to="end"`; log `message_in`/`guardrail_blocked`; count strikes and create one `chat_flagged` ticket on the 3rd.
2. `mask_pii_for_model` (custom `wrap_model_call`) — G7 input side: mask phone/CNIC/email/card in every message sent to the model with the project's `[PHONE]`/`[CNIC]`/`[EMAIL]`/`[CARD]` labels.
3. `model_limit` (LangChain `ModelCallLimitMiddleware`, `run_limit=8`, `exit_behavior="end"`) — G9 per customer message; a resumed run after a staff decision counts again from zero.
4. `log_approval_decisions` (custom `after_model`) — G8: log each staff reject with its reason once the HITL node resumes.
5. `log_tool_calls` (custom `wrap_tool_call`, outermost) — L5/R28: log every tool call and convert tool exceptions to error `ToolMessage`s so chat continues.
6. `hitl` (LangChain `HumanInTheLoopMiddleware`, `issue_refund` only) — G8: pause before the refund tool, show order/item/reason/amount, and accept approve/reject with reason.
7. `note_refund_request` (custom `after_model`) — G5-b/G8: record the pending gate as a non-counted `approval` line (`pending=true`).
8. `tool_limit` (LangChain `ToolCallLimitMiddleware`, `tool_name="issue_refund"`, `thread_limit=2`, `exit_behavior="end"`) — G9: every attempted refund counts, approved or rejected; the 3rd is blocked before HITL.
9. `log_message_out` (custom `after_model`) — L2: log the final reply after all output checks.
10. `check_output_leak` (custom `after_model`) — G6/G4: replace a canary-leaking reply with the G3 reply, log `prompt_leak_blocked`, and count a strike.
11. `mask_pii_output` (custom `after_model`) — G7 output side: mask personal data in the final reply before the customer sees it.

`before_model` hooks run in registration order. `after_model` hooks run in reverse registration order, so the effective output path is `mask_pii_output -> check_output_leak -> log_message_out -> tool_limit -> note_refund_request -> log_approval_decisions -> model_limit`. `wrap_tool_call` wrappers run outermost-first, so `log_tool_calls` catches errors raised inside HITL/tool execution.

HITL mode decision (documented): **`batched`** was chosen for Feature 3. Each `action_requests` entry still gets exactly one staff decision and reason, and the resume payload is `{"decisions": [...]}`; this matches the CLI and eval auto-reject flow. The TECH-REQUIREMENTS allow either batched or `per_call` mode.
