# Tasks: Store tools and privacy

- Plan: specs/01-store-tools/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (R1–R18): Write failing unit tests for every acceptance criterion (R1-a through R18-a) | Files: tests/test_store.py | Done when: `uv run pytest tests/test_store.py` runs and fails because feature code does not exist yet
- [ ] 2 (R3, R4, R5): Build `mask_pii(text)` for phone, CNIC, email, and card numbers | Files: copilot/safety.py | Done when: `test_R5a` passes
- [ ] 3 (R1, R2, R3, R4, R6, R18): Build `normalize_order_id`, `Store.__init__`, `get_order`, and `find_products` | Files: copilot/store.py | Done when: `test_R1a` through `test_R6c` pass
- [ ] 4 (R7–R14, R18): Build `check_refund`, `issue_refund`, and `list_refunds` | Files: copilot/store.py | Done when: `test_R7a` through `test_R14a` pass
- [ ] 5 (R15–R18): Build `create_ticket` and `list_tickets` | Files: copilot/store.py | Done when: all 29 tests in `tests/test_store.py` pass
- [ ] Last: run `uv run pytest`, verify Part 7 manual checks, set spec status to Done | Done when: all tests are green and manual checks match
