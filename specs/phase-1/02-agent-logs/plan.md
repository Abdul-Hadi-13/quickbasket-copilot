# Plan: Support chat agent and logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build Feature 2 in plain Python + LangChain 1.x with no global data state. Implement `copilot/logs.py` first (JSONL `log_event` and `summarize_logs`) with PII masking and truncation rules, because both agent and CLI depend on it. Then build `copilot/agent.py` with the 5 contracted tools wrapping `Store` methods, a policy-aware system prompt (R25), `create_agent` memory via checkpointer, and a small logging middleware/hooks layer that records `message_in`, `tool_call`, `message_out`, and `error` without crashing on tool failures (R28). Finally build `copilot/cli.py` chat/log commands (fresh `thread_id`, `new`/`exit`, tool-step display, final reply after run ends). Tests use `tests/fakes.py` and `tmp_path` only (no real model/network). G1-G9/HITL guardrails are deferred to Feature 3 (Option A).

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| specs/02-agent-logs/spec.md | new | Feature 2 spec (R24-R29, L1-L8) |
| specs/02-agent-logs/plan.md | new | This implementation plan |
| specs/02-agent-logs/tasks.md | new | Small task breakdown with checks |
| tests/test_logs.py | new | Unit tests for `log_event` and `summarize_logs` (L1-L7 contract/shapes) |
| tests/test_agent.py | new | Unit tests for agent tools, prompt behavior hooks, memory, logging, and tool-error handling using fake model |
| copilot/logs.py | new | `log_event(...)` and `summarize_logs(...)` JSONL logging + PII masking + truncation |
| copilot/agent.py | new | `TOOL_NAMES`, tool definitions, system prompt builder, logging middleware, `build_agent(...)` |
| copilot/cli.py | new | `chat` and `logs` commands (`--last N`), tool-step display, `new`/`exit`, no triage command in Feature 2 |

## 3. Data
Log file: `logs/copilot.jsonl` (or a passed `log_path`) as JSON Lines (one object per line).

Example line:
```json
{"time":"2026-12-21T14:05:09","level":"INFO","event":"tool_call","thread_id":"chat-1","tool":"get_order","args":{"order_id":"QB-1001"},"ok":true,"ms":12}
```

Agent runtime state (in memory only, per process/chat session):
```python
{
  "thread_id": "uuid-or-random-id",
  "checkpointer": "InMemorySaver()",
  "store": "Store(data_dir='data', today=store_today())",
  "log_path": "logs/copilot.jsonl"
}
```

Tool/summary shapes (contract):
```python
TOOL_NAMES = ["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]
summary = {
  "messages_in": 0, "messages_out": 0, "tool_calls": 0, "tool_errors": 0,
  "blocked": 0, "refunds_approved": 0, "refunds_rejected": 0, "errors": 0
}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `log_event(path, event, level="INFO", **fields)` | file path, event name, level, event fields | dict of written log line; appends one JSON line | L1-L6 |
| `summarize_logs(path)` | file path | summary dict with exact 8 counters | L7 |
| `TOOL_NAMES` | module constant | list of 5 tool names in contract order | R24 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | chat model, `Store`, optional checkpointer, log path | LangChain agent (via `create_agent`) with 5 tools + prompt + memory + logging | R24-R29, L1-L5 |
| `copilot.cli chat` command (internal CLI handler) | stdin/stdout loop, env/config model+store | interactive terminal chat session | R26-R28, L8 context |
| `copilot.cli logs` command (internal CLI handler) | optional `--last N` | prints summary or last N log lines | L7, L8 |

Planned internal helpers (small, testable where useful):
| Function | Input | Output | Rules |
|---|---|---|---|
| `mask_for_log(value)` (logs) | any JSON-like value | value with PII masked in strings nested in dict/list | L4 |
| `truncate_text(text, limit)` (logs) | text, limit | truncated text | L4 |
| `build_system_prompt(policies_text)` / prompt constant builder (agent) | policies text | system prompt string including R25 behavior rules | R25, R29 |
| tool wrappers (`get_order`..`create_ticket`) (agent) | tool args from model | JSON/text tool result; logs call | R24, L5, R28 |

## 5. Screens
Terminal screens/flows (no GUI):

1. **Chat** (`uv run python -m copilot.cli chat`)
   - Shows a short start hint (e.g. `Type 'new' for a new chat, 'exit' to quit.`)
   - Reads user input lines
   - While agent works, prints tool steps (clear/simple), e.g. `...using get_order {'order_id': 'QB-1005'}`
   - Prints final reply only after run completes
   - `new` => generates fresh `thread_id`, keeps process running, prints `Started a new chat.`
   - `exit` => exits cleanly

2. **Logs summary** (`uv run python -m copilot.cli logs`)
   - Prints readable summary of the 8 counters

3. **Logs tail** (`uv run python -m copilot.cli logs --last 20`)
   - Prints last 20 log lines in readable form (not raw JSON requirement stated, but easy to read)

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R24a_tool_names_exactly_five` | R24-a | `tests/test_agent.py` |
| `test_R24b_issue_refund_tool_callable_without_approval_gate` | R24-b | `tests/test_agent.py` |
| `test_R25a_agent_uses_get_order_tool_for_order_fact` | R25-a | `tests/test_agent.py` |
| `test_R25b_agent_checks_refund_before_promising_or_issuing` | R25-b | `tests/test_agent.py` |
| `test_R25c_system_prompt_includes_language_and_scope_rules` | R25-c (instruction contract) | `tests/test_agent.py` |
| `test_R25d_system_prompt_includes_quickbasket_only_and_ticket_fallback` | R25-d (instruction contract) | `tests/test_agent.py` |
| `test_R26a_same_thread_remembers_previous_message` | R26-a | `tests/test_agent.py` |
| `test_R26b_different_threads_do_not_share_memory` | R26-b | `tests/test_agent.py` |
| `test_R27a_cli_shows_tool_step_before_final_reply` | R27-a | `tests/test_agent.py` |
| `test_R27b_cli_new_starts_fresh_chat_with_confirmation` | R27-b | `tests/test_agent.py` |
| `test_R27c_cli_exit_ends_cleanly` | R27-c | `tests/test_agent.py` |
| `test_R28a_tool_error_apologizes_offers_ticket_and_chat_continues` | R28-a | `tests/test_agent.py` |
| `test_L1a_log_event_writes_one_json_object_per_line` | L1-a | `tests/test_logs.py` |
| `test_L2a_log_event_includes_time_level_event_and_thread_id` | L2-a | `tests/test_logs.py` |
| `test_L3a_message_and_tool_events_use_info_level` | L3-a | `tests/test_logs.py` |
| `test_L3b_error_event_uses_error_level` | L3-b | `tests/test_logs.py` |
| `test_L3c_guardrail_and_approval_event_shapes_supported` | L3-c | `tests/test_logs.py` |
| `test_L4a_log_event_masks_pii_in_nested_fields` | L4-a | `tests/test_logs.py` |
| `test_L4b_message_text_truncated_to_500_chars` | L4-b | `tests/test_logs.py` |
| `test_L4c_blocked_text_truncated_to_200_chars` | L4-c | `tests/test_logs.py` |
| `test_L5a_tool_call_log_contains_tool_args_ok_ms` | L5-a | `tests/test_logs.py` |
| `test_L6a_approval_log_contains_tool_decision_reason` | L6-a | `tests/test_logs.py` |
| `test_L7a_summarize_logs_returns_exact_counters` | L7-a | `tests/test_logs.py` |
| `test_L8a_cli_logs_prints_summary` | L8-a | `tests/test_agent.py` |
| `test_L8b_cli_logs_last_n_prints_readable_lines` | L8-b | `tests/test_agent.py` |

Notes:
- R29 is enforced by code review/contract (no model creation in agent/logs/cli; config owns model) and is covered indirectly by existing setup tests + implementation constraints; no network test will be added.
- Feature 2 tests for L3/L6 include direct `log_event` shape/counter checks for guardrail/approval events; live emission of those events is deferred to Feature 3.

## 7. Risks
- **LangChain 1.x middleware/tool-error API mismatch:** mitigate by implementing against installed `langchain==1.x` APIs and using fake-model tests to pin behavior; keep tool error handling explicit.
- **Logging PII in nested tool args:** mitigate by recursive masking before JSON serialization and tests with nested dict/list args.
- **Agent/tool-call logging order and double-logging:** mitigate by centralizing logging in one middleware path and asserting exact events/counts in tests.
- **CLI tests hanging on input loop:** mitigate by testing CLI handlers with scripted input/monkeypatched stdin/stdout and exiting via `exit`.
- **Memory leaking across chats:** mitigate by explicit `thread_id` per chat and tests for same vs different thread IDs.
- **Prompt nondeterminism (R25 language/style):** mitigate by testing tool usage/memory/error behavior with fake model and asserting prompt contains required policy/instruction text.
