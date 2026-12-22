# Plan: Store tools and privacy

- Spec: specs/01-store-tools/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build Feature 1 in plain Python with no AI calls and no global state. Put personal data masking (`mask_pii`) in `copilot/safety.py`, and put order normalization, catalog lookup, refund validation, refund issuing, and ticket management inside the `Store` class in `copilot/store.py`. Write one `pytest` test per acceptance criterion in `tests/test_store.py` first, then implement each task until all tests pass.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/safety.py | new | `mask_pii(text)` to mask phone, CNIC, email, and card numbers (R5) |
| copilot/store.py | new | `normalize_order_id(text)` and `Store` class for orders, products, refunds, and tickets (R1–R4, R6–R18) |
| tests/test_store.py | new | Unit tests for every acceptance criterion R1-a through R18-a |

## 3. Data
Each `Store(data_dir="data", today=None)` instance loads read-only JSON from `data/orders.json` and `data/products.json` and stores its own in-memory lists:
```python
refunds = [{"refund_id": "RF-0001", "order_id": "QB-1001", "sku": "F-102", "reason": "damaged", "amount": 520}]
tickets = [{"ticket_id": "T-0001", "summary": "Rider was late", "category": "delivery_problem", "priority": "normal", "order_id": "QB-1001"}]
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| mask_pii(text) | text | text with `[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]` labels | R4, R5 |
| normalize_order_id(text) | text | `"QB-1001"` or `None` | R1 |
| Store(data_dir="data", today=None) | data folder, optional date string | Store instance with empty tickets and refunds | R18 |
| store.get_order(order_id) | order ID in any form | order dict (masked phone & note, enriched items) or `None` | R1–R4 |
| store.find_products(query) | search text | list (max 5) of product dicts | R6 |
| store.check_refund(order_id, sku, reason) | order ID, SKU, reason | `{"eligible": bool, "amount": int, "message": str}` | R7–R13 |
| store.issue_refund(order_id, sku, reason) | order ID, SKU, reason | `{"ok": True, "refund_id": "RF-0001", "amount": int}` or `{"ok": False, "error": str}` | R14 |
| store.create_ticket(summary, category, priority, order_id=None) | summary, category, priority, optional order ID | `{"ok": True, "ticket_id": "T-0001"}` or `{"ok": False, "error": str}` | R15–R17 |
| store.list_tickets() | none | list of ticket dicts | R17, R18 |
| store.list_refunds() | none | list of refund dicts | R14, R18 |

## 5. Screens
No UI or CLI screen in Feature 1; functions are verified via `pytest` and direct Python calls in the terminal.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| test_R1a_normalize_order_id_variants | R1-a | tests/test_store.py |
| test_R1b_invalid_order_id_returns_none | R1-b | tests/test_store.py |
| test_R2a_get_order_returns_full_details | R2-a | tests/test_store.py |
| test_R2b_unknown_order_returns_none | R2-b | tests/test_store.py |
| test_R3a_get_order_masks_phone_number | R3-a | tests/test_store.py |
| test_R4a_get_order_masks_pii_in_delivery_note | R4-a | tests/test_store.py |
| test_R5a_mask_pii_replaces_all_sensitive_types | R5-a | tests/test_store.py |
| test_R6a_find_products_matches_name_or_sku | R6-a | tests/test_store.py |
| test_R6b_find_products_limits_to_5_results | R6-b | tests/test_store.py |
| test_R6c_find_products_empty_query_returns_empty | R6-c | tests/test_store.py |
| test_R7a_undelivered_order_not_eligible_for_refund | R7-a | tests/test_store.py |
| test_R8a_sku_not_in_order_not_eligible | R8-a | tests/test_store.py |
| test_R8b_sku_matching_is_case_insensitive | R8-b | tests/test_store.py |
| test_R9a_reason_accepts_case_and_spaces | R9-a | tests/test_store.py |
| test_R9b_unknown_reason_is_refused | R9-b | tests/test_store.py |
| test_R10a_changed_mind_refused_for_fresh | R10-a | tests/test_store.py |
| test_R10b_changed_mind_refused_for_electronics | R10-b | tests/test_store.py |
| test_R11a_fresh_day_1_is_eligible | R11-a | tests/test_store.py |
| test_R11b_fresh_day_2_is_too_late | R11-b | tests/test_store.py |
| test_R11c_non_fresh_day_7_is_eligible | R11-c | tests/test_store.py |
| test_R11d_non_fresh_day_8_is_too_late | R11-d | tests/test_store.py |
| test_R12a_refund_excludes_delivery_fee | R12-a | tests/test_store.py |
| test_R13a_item_cannot_be_refunded_twice | R13-a | tests/test_store.py |
| test_R14a_refused_refund_uses_no_number | R14-a | tests/test_store.py |
| test_R15a_create_ticket_normalizes_order_id | R15-a | tests/test_store.py |
| test_R15b_create_ticket_rejects_bad_summary_or_unknown_order | R15-b | tests/test_store.py |
| test_R16a_create_ticket_rejects_invalid_category_or_priority | R16-a | tests/test_store.py |
| test_R17a_ticket_ids_increment_sequentially | R17-a | tests/test_store.py |
| test_R18a_separate_stores_do_not_share_state | R18-a | tests/test_store.py |

## 7. Risks
- Regex order in `mask_pii`: a 16-digit card pattern or `+92` phone pattern could overlap if ordered poorly; test all formats together (R5-a) and ensure order IDs (`QB-1001`) and prices are never matched.
- Date parsing in `check_refund`: `delivered_on` can be `None` for non-delivered orders; check `status == "delivered"` before computing `(today - delivered_on).days`.
