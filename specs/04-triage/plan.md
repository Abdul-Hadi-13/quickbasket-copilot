# Plan: Ticket triage

- Spec: specs/04-triage/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Create `copilot/triage.py` with the `TicketTriage` Pydantic model (strictly typed `Literal` fields), `apply_priority_rules(triage, text)` in plain Python for deterministic keyword/order-ID/summary rules, and `triage_message(text, model)` calling `model.with_structured_output(TicketTriage)` once without creating any model internally. Add the `triage` subcommand to `copilot/cli.py` and triage category scoring to `evals/run_evals.py`.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/triage.py | new | `TicketTriage`, `apply_priority_rules`, `triage_message` (R19–R23) |
| copilot/cli.py | changed | Add `triage "<message>"` subcommand printing the structured result (R19) |
| evals/run_evals.py | changed | Score triage category accuracy against `evals/cases.jsonl` (G11) |
| tests/test_triage.py | new | Unit tests for R19–R23 and CLI `triage` using `FakeChatModel` |

## 3. Data
`TicketTriage` Pydantic model fields:
```python
TicketTriage(
    category="delivery_problem",  # order_status|refund|delivery_problem|product_question|complaint|other
    priority="normal",            # low|normal|high|urgent
    language="roman_urdu",        # english|urdu|roman_urdu|mixed
    order_id="QB-1017",           # QB-XXXX or None
    summary="Order QB-1017 delayed by 3 hours",
    needs_human=False,
)
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| TicketTriage | Pydantic fields | validated triage object | R19 |
| apply_priority_rules(triage, text) | `TicketTriage`, customer `text` | updated `TicketTriage` | R20–R23 |
| triage_message(text, model) | customer `text`, chat `model` | `TicketTriage` | R19–R23 |
| cli.py `triage` | `"message"` argument | prints triage JSON/fields | R19 |

## 5. Screens
Terminal command `uv run python -m copilot.cli triage "<message>"` prints the structured triage fields cleanly.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| test_R19a_triage_english_product_question | R19-a | tests/test_triage.py |
| test_R19b_triage_roman_urdu_delivery_problem | R19-b | tests/test_triage.py |
| test_R20a_order_id_extracted_when_model_misses_it | R20-a | tests/test_triage.py |
| test_R20b_invalid_order_id_normalized_to_none | R20-b | tests/test_triage.py |
| test_R21a_safety_word_escalates_to_urgent | R21-a | tests/test_triage.py |
| test_R21b_shocked_does_not_trigger_shock_rule | R21-b | tests/test_triage.py |
| test_R22a_legal_or_social_media_escalates_to_high | R22-a | tests/test_triage.py |
| test_R22b_safety_and_legal_keeps_urgent | R22-b | tests/test_triage.py |
| test_R23a_summary_single_line_max_120_chars | R23-a | tests/test_triage.py |

## 7. Risks
- Whole-word regex boundaries: `"shocked"` must not match `"shock"`, while `"smoke!"` must match `"smoke"`. Use `\b...\b` word boundaries.
- Do not create a model inside `copilot/triage.py`; always use the `model` passed to `triage_message(text, model)`.
