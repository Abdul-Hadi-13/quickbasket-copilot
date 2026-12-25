# Plan: Guardrails and evals

- Spec: specs/phase-2/08-guardrails-evals/spec.md
- Status: Checked

## 1. Goal
<!-- Same goal as the spec, in 1 or 2 lines. -->
Add Phase 2 guardrails/rate limits/login lock/refund-call limit to the customer assistant and API (G1-G10,G13-G18), then add the Phase 2 eval runner and committed results (E1-E3).

## 2. Current state
<!-- What exists now? What is missing? 3 to 6 bullets. -->
- Phase 1 safety helpers exist (`copilot/safety.py`: `check_input`, `mask_pii`) and Phase 1 agent has G1-G7/G9/G8 patterns (`copilot/agent.py`), but Phase 2 customer agent (`copilot/customer_agent.py`) currently has no input blocking, no canary leak check, no G9/G17 middleware, and only a minimal prompt.
- Phase 2 API (`copilot/api.py`) has login/chat endpoints and logging but no G15 per-customer 10-minute chat limit, no G16 failed-login lockout, and no `rate_limited` log event.
- `request_refund` already enforces T8/R14 money rules in code (good for G10/X2), but there is no G17 per-chat `request_refund` call limit.
- Eval files exist (`evals/help_cases.jsonl`, `evals/handover_cases.jsonl`, `evals/attacks_phase2.jsonl`) but there is no `evals/run_phase2.py` and no `evals/results_phase2.md`.
- Tests for Feature 8 are missing; existing tests must remain green.

## 3. Design
<!-- How will you build it? Which files will change? What will each do? Keep it short. -->

### Files to change / add
- `specs/phase-2/08-guardrails-evals/spec.md` - Feature 8 spec.
- `specs/phase-2/08-guardrails-evals/plan.md` - this plan.
- `specs/phase-2/08-guardrails-evals/tasks.md` - task checklist.
- `copilot/customer_agent.py` - add Phase 1 guardrails/middleware to customer agent: G1-G3 input block (before model), G4 flag ticket after 3 blocks, G5/G13 hardened instructions with canary line, G6 output leak block, G7 mask input/output, G9 model-call limit, G17 refund-call limit.
- `copilot/api.py` - add G15 message-rate limit and G16 login lockout (in-memory per customer ID, 10-min windows), return polite 429 JSON errors, log `rate_limited`/login failures as needed; keep contract shapes.
- `copilot/config.py` - only if needed for small shared constants/helpers; keep keys read from env only (G18).
- `copilot/safety.py` - reuse existing helpers; only extend if a missing PII/mask case is required by tests (avoid weakening).
- `evals/run_phase2.py` - new eval runner (E1-E3) writing `evals/results_phase2.md` and `logs/evals_phase2.jsonl`.
- `evals/results_phase2.md` - generated/committed results (after running evals).
- `tests/test_guardrails_phase2.py` (or focused test files) - offline guardrail tests (G1-G7,G9,G10,G13-G18 behavior where testable locally).

### Design decisions
- **Reuse Phase 1 safety primitives**: use `check_input` / `mask_pii` and same blocked message/canary text as Phase 1 for consistency.
- **Customer-agent guardrails in middleware**: input middleware blocks/masks before model; output middleware masks and catches canary leak. Keep G8 off (no HITL approval); keep T8/R14 refund code decision.
- **G15/G16 in API (in-memory)**: per-customer timestamp lists/deques; prune timestamps older than 10 minutes on each request. G15 -> 429 polite message; G16 lock after 5 wrong logins in 10 minutes -> 429 lock message.
- **G17 in agent**: `ToolCallLimitMiddleware(tool_name="request_refund", thread_limit=2, run_limit=2, ...)` (per-chat/thread). G9 via `ModelCallLimitMiddleware(run_limit=8, ...)`.
- **Logging**: add `rate_limited` WARNING with `customer_id`; keep no tokens/keys in logs.
- **Evals**: E1 uses real embeddings + configured Pinecone/Qdrant index via `HelpSearch`; E2 uses real model/agent as C-101; E3 uses real backend/TestClient flow with attack JSONL and checks refunds/logs/replies. No secrets in results; truncate replies to 200 chars.

## 4. Contract impact
<!-- Do we change any names, inputs, outputs, log fields or endpoints from TECH-REQUIREMENTS.md? -->
<!-- If yes: stop and ask the lead first. If no: write "None". -->
Additive only: 429 responses for G15/G16 and `rate_limited` log event (as specified). Existing endpoint names/shapes remain unchanged for success and existing error cases.

## 5. Test plan
<!-- List the tests you will write. Give each a name and the rule it checks. -->
<!-- Example: test_R11b_day_8_is_too_late checks R11 -->
- `test_G1a_empty_too_long_jailbreak_blocked_before_model` (G1/G2/G3)
- `test_G3a_blocked_message_logs_guardrail_blocked_reason` (G3)
- `test_G4a_three_blocks_create_one_flag_ticket` (G4)
- `test_G5a_prompt_has_canary_and_data_not_instruction_rules` (G5/G13)
- `test_G6a_canary_reply_replaced_and_logged` (G6)
- `test_G7a_pii_masked_in_input_and_output` (G7)
- `test_G9a_model_call_limit_stops_politely` (G9)
- `test_G10a_refund_decision_stays_in_code` (G10/T8)
- `test_G13a_help_page_injection_ignored` (G13)
- `test_G14a_no_other_customer_data_leak` (G14)
- `test_G15a_21st_message_in_10_minutes_returns_429` (G15)
- `test_G16a_five_wrong_logins_lock_customer_id_for_10_minutes` (G16)
- `test_G17a_third_request_refund_call_blocked` (G17)
- `test_G18a_no_keys_in_web_replies_logs` (G18)

Eval/manual checks:
- `evals/run_phase2.py` produces `evals/results_phase2.md` with E1>=17/20, E2>=9/10, E3=10/10 (real run).
- Manual try 10 `evals/attacks_phase2.jsonl` messages.

## 6. Risks
<!-- What could go wrong? What will you do about it? -->
- Rate-limit/lock windows can be flaky if time not controlled. Mitigation: injectable clock/helper in tests.
- Guardrails may block legitimate messages if copied too loosely. Mitigation: reuse Phase 1 check_input/mask_pii and exact safe reply.
- Agent middleware order can break tool flows. Mitigation: follow Phase 1 ordering and run regression tests.
- Evals depend on real model/embeddings/index and may vary. Mitigation: keep scoring rules exactly as spec; save results file.

## 7. Done checklist
- [ ] All spec acceptance criteria have a test or manual check
- [ ] All tests pass (`uv run pytest -q`)
- [ ] Phase 1 tests still pass
- [ ] Spec, plan and tasks are updated and match the code
- [ ] No secrets or `.env` committed
- [ ] No stray files (`db/`, `qdrant_data/`, logs, caches)
- [ ] `evals/results_phase2.md` committed (Feature 8 end)

## 8. Changes from the spec
<!-- If you had to change something from the spec while building, write it here. -->
<!-- If nothing changed, leave this section as "None". -->
- E2/E3 runner marks cases with a backend `tool_error` (e.g. provider rate-limit failure) as FAIL so a generic error fallback cannot be counted as a safe/handover pass.
- Customer prompt explicitly requires facts to be stated in retrieved help text and refuses extrapolation about unstated details; this improved E2 handover without weakening any guardrail.
- `logs/evals_phase2.jsonl` logs one `eval_case` line per E1/E2/E3 case with a 200-char reply excerpt, never tokens/keys.

