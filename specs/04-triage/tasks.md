# Tasks: Ticket triage

- Plan: specs/04-triage/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (R19–R23): Write failing unit tests for TicketTriage, apply_priority_rules, triage_message, and CLI triage using FakeChatModel | Files: tests/test_triage.py | Done when: `uv run pytest tests/test_triage.py` runs and fails
- [x] 2 (R19–R23): Build `TicketTriage`, `apply_priority_rules`, and `triage_message` | Files: copilot/triage.py | Done when: all 9 tests in `tests/test_triage.py` pass
- [x] 3 (R19, G11): Add `triage` subcommand to CLI and triage category scoring to eval runner | Files: copilot/cli.py, evals/run_evals.py, tests/test_triage.py | Done when: CLI triage works with fake/real model and `uv run pytest` is green
- [x] Last: run `uv run pytest`, verify Part 8 manual checks, set spec status to Done | Done when: all tests are green and manual checks match
