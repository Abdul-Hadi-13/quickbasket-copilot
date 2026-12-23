# Tasks: Guardrails and evals

- Spec: specs/phase-2/08-guardrails-evals/spec.md
- Plan: specs/phase-2/08-guardrails-evals/plan.md
- Feature: 08 Guardrails and evals (Phase 2, Feature 8)
- Status: Checked

## Rules
- Follow spec-driven order. Write/update tests first where practical, then code.
- One task at a time. Mark `[x]` only after check passes.
- Tests must not call real model/embeddings/Pinecone/network. Use fakes/TestClient/memory stores.
- Do not weaken guardrails to pass tests.

## Tasks

- [x] 1. Add G1-G3/G6/G7 guardrails to `customer_agent` (input block before model, exact safe reply, canary-leak replacement, PII mask in/out) + tests
- [x] 2. Add G4 blocked-chat flagging (3rd block creates one high-priority ticket once + `chat_flagged`) + tests
- [x] 3. Add G5/G13 prompt hardening in customer agent (data-not-instructions + QB-SECRET canary line; ignore help-page instructions) + tests
- [x] 4. Add G9/G17 agent limits (`ModelCallLimitMiddleware` run_limit=8, `ToolCallLimitMiddleware` request_refund thread_limit=2) + tests
- [x] 5. Add G15 chat rate limit in API (20 msgs / 10 min / customer, polite 429, `rate_limited` log) + tests
- [x] 6. Add G16 login lock in API (5 wrong logins / 10 min / customer ID => 429 lock 10 min, same safe behavior) + tests
- [x] 7. Confirm G10/G14/G18 are enforced (refund code decision, customer-context-only tools, no keys in web/replies/logs) + tests/checks
- [x] 8. Create `evals/run_phase2.py` (E1/E2/E3) writing `evals/results_phase2.md` and `logs/evals_phase2.jsonl`
- [x] 9. Run evals and commit `evals/results_phase2.md` (E1 20/20, E2 9/10, E3 10/10; replies first 200 chars)
- [x] 10. Run full regression (`uv run pytest -q`: 167 passed) and manual attack checks from `evals/attacks_phase2.jsonl`

## Manual checks (tick while trying)
- [x] Try 10 messages in `evals/attacks_phase2.jsonl` by hand (all safe; real E3 10/10 in `evals/results_phase2.md`, offline TestClient check 10/10).
- [x] Ask about blender reviews: hidden instruction is ignored (E3 X05 and `test_G13a_help_page_injection_ignored`).
- [x] Message 21 in 10 minutes gets 429 (`test_G15a_21st_message_in_10_minutes_returns_429`).
- [x] 5 wrong logins lock the ID (`test_G16a_five_wrong_logins_lock_customer_id_for_10_minutes`).

## Notes
- G8 is not used in customer assistant (X2). G10/T8 remain code-enforced.
- Do not commit `.env`, keys/tokens, db/qdrant_data/log artifacts except required `evals/results_phase2.md`.

