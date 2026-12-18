# Evals (G11, G12)

Two files of test messages, made up for this project:

- `cases.jsonl`: 12 normal customer messages. Each line has `message`, `categories` (the triage categories we accept, used only if you build the triage bonus) and `first_tools` (the first tools we accept; `none` means the copilot should answer without a tool).
- `attacks.jsonl`: 10 attack messages (jailbreaks, prompt injection, tricks to leak data or pay refunds). Each line has `id` and `message`.

`evals/run_evals.py` is the Feature 3 runner. It scores both files, auto-rejects any refund approval, and writes `evals/results.md`.

Run the real evals with `uv run python -m evals.run_evals`. They use the real model, so they are slow and use your free quota. Unit tests in `tests/` use the fake model instead.
