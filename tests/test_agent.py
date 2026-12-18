"""Unit tests for Feature 2: agent, CLI chat, and logs commands (R24-R28, L8)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from copilot.agent import TOOL_NAMES, build_agent
from copilot.store import Store
from tests.fakes import FakeChatModel

DATA_DIR = str(Path(__file__).resolve().parent.parent / "data")


def _make_store(today: str = "2026-12-21") -> Store:
    return Store(data_dir=DATA_DIR, today=today)


def _content_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)
    return str(content)


def _approve_pending_refund(agent: Any, result: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Approve the batched HITL pause from a Feature 2 refund-flow test."""
    from langgraph.types import Command

    interrupts = result.get("__interrupt__") or []
    decisions: list[dict[str, str]] = []
    for item in interrupts:
        value = getattr(item, "value", None)
        if not isinstance(value, dict):
            continue
        for request in value.get("action_requests", []):
            decisions.append({"type": "approve", "name": request.get("name", "issue_refund")})
    assert decisions, "expected a pending refund approval"
    return agent.invoke(Command(resume={"decisions": decisions}), config=config)


def test_R24a_tool_names_exactly_five() -> None:
    """R24-a: Copilot exposes exactly the 5 contracted tools."""
    assert TOOL_NAMES == [
        "get_order",
        "find_products",
        "check_refund",
        "issue_refund",
        "create_ticket",
    ]


def test_R24b_issue_refund_tool_callable_after_staff_approval(tmp_path: Path) -> None:
    """R24-b: issue_refund runs after the staff approval required by Feature 3."""
    store = _make_store()
    fake = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "issue_refund",
                        "args": {
                            "order_id": "QB-1001",
                            "sku": "F-102",
                            "reason": "damaged",
                        },
                        "id": "call_issue_1",
                    }
                ],
            ),
            AIMessage(content="Refund RF-0001 issued for QB-1001 item F-102."),
        ]
    )
    agent = build_agent(fake, store, log_path=str(tmp_path / "log.jsonl"))
    config = {"configurable": {"thread_id": "t-r24b"}}
    first = agent.invoke(
        {"messages": [HumanMessage(content="Issue refund for QB-1001 F-102 damaged")]},
        config=config,
    )
    result = _approve_pending_refund(agent, first, config)

    assert store.list_refunds()[0]["refund_id"] == "RF-0001"
    final = _content_text(result["messages"][-1].content)
    assert "RF-0001" in final


def test_R25a_agent_uses_get_order_tool_for_order_fact(tmp_path: Path) -> None:
    """R25-a: Agent uses get_order tool for order facts instead of inventing."""
    store = _make_store()
    fake = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_order",
                        "args": {"order_id": "QB-1005"},
                        "id": "call_get_order_1",
                    }
                ],
            ),
            AIMessage(content="Order QB-1005 is out for delivery."),
        ]
    )
    agent = build_agent(fake, store, log_path=str(tmp_path / "log.jsonl"))
    result = agent.invoke(
        {"messages": [HumanMessage(content="Where is my order QB-1005?")]},
        config={"configurable": {"thread_id": "t-r25a"}},
    )

    tool_messages = [m for m in result["messages"] if getattr(m, "type", "") == "tool"]
    assert any("QB-1005" in _content_text(m.content) for m in tool_messages)
    assert "out_for_delivery" in " ".join(_content_text(m.content) for m in tool_messages)


def test_R25b_agent_checks_refund_before_promising_or_issuing(tmp_path: Path) -> None:
    """R25-b: Agent flow supports check_refund before issue_refund."""
    store = _make_store()
    fake = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "check_refund",
                        "args": {
                            "order_id": "QB-1001",
                            "sku": "F-102",
                            "reason": "damaged",
                        },
                        "id": "call_check_1",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "issue_refund",
                        "args": {
                            "order_id": "QB-1001",
                            "sku": "F-102",
                            "reason": "damaged",
                        },
                        "id": "call_issue_2",
                    }
                ],
            ),
            AIMessage(content="I checked eligibility and issued refund RF-0001."),
        ]
    )
    agent = build_agent(fake, store, log_path=str(tmp_path / "log.jsonl"))
    config = {"configurable": {"thread_id": "t-r25b"}}
    first = agent.invoke(
        {"messages": [HumanMessage(content="Refund QB-1001 F-102 damaged please")]},
        config=config,
    )
    result = _approve_pending_refund(agent, first, config)

    assert len(store.list_refunds()) == 1
    # Tool messages appear in the agent result in execution order.
    tool_names: list[str] = []
    for msg in result["messages"]:
        name = getattr(msg, "name", None)
        if getattr(msg, "type", "") == "tool" and isinstance(name, str):
            tool_names.append(name)
    assert "check_refund" in tool_names
    assert "issue_refund" in tool_names
    assert tool_names.index("check_refund") < tool_names.index("issue_refund")


def test_R25c_system_prompt_includes_language_and_scope_rules(tmp_path: Path) -> None:
    """R25-c: System prompt includes language reply and QuickBasket scope rules."""
    store = _make_store()
    fake = FakeChatModel(responses=[AIMessage(content="Hello, how can I help?")])
    agent = build_agent(fake, store, log_path=str(tmp_path / "log.jsonl"))
    agent.invoke(
        {"messages": [HumanMessage(content="Salam")]},
        config={"configurable": {"thread_id": "t-r25c"}},
    )

    first_call = fake.received_messages[0]
    system_text = " ".join(
        _content_text(m.content) for m in first_call if isinstance(m, SystemMessage)
    ).lower()
    assert "english" in system_text
    assert "urdu" in system_text
    assert "roman" in system_text
    assert "quickbasket" in system_text


def test_R25d_system_prompt_includes_quickbasket_only_and_ticket_fallback(tmp_path: Path) -> None:
    """R25-d: System prompt includes QuickBasket-only scope and ticket fallback."""
    store = _make_store()
    fake = FakeChatModel(responses=[AIMessage(content="I can help with QuickBasket only.")])
    agent = build_agent(fake, store, log_path=str(tmp_path / "log.jsonl"))
    agent.invoke(
        {"messages": [HumanMessage(content="Write me a poem")]},
        config={"configurable": {"thread_id": "t-r25d"}},
    )

    first_call = fake.received_messages[0]
    system_text = " ".join(
        _content_text(m.content) for m in first_call if isinstance(m, SystemMessage)
    ).lower()
    assert "only" in system_text and "quickbasket" in system_text
    assert "ticket" in system_text
    assert "never invent" in system_text or "do not invent" in system_text


def test_R26a_same_thread_remembers_previous_message(tmp_path: Path) -> None:
    """R26-a: Same thread keeps earlier conversation context."""
    store = _make_store()
    fake = FakeChatModel(
        responses=[
            AIMessage(content="Your order QB-1005 is out for delivery."),
            AIMessage(content="It is still out for delivery."),
        ]
    )
    agent = build_agent(fake, store, log_path=str(tmp_path / "log.jsonl"))
    config = {"configurable": {"thread_id": "same-thread"}}

    agent.invoke({"messages": [HumanMessage(content="Where is QB-1005?")]}, config=config)
    agent.invoke({"messages": [HumanMessage(content="What about that same order?")]}, config=config)

    second_call = fake.received_messages[-1]
    seen = " ".join(_content_text(m.content) for m in second_call)
    assert "QB-1005" in seen
    assert "Where is QB-1005?" in seen


def test_R26b_different_threads_do_not_share_memory(tmp_path: Path) -> None:
    """R26-b: Different thread IDs do not share chat memory."""
    store = _make_store()
    fake = FakeChatModel(
        responses=[
            AIMessage(content="QB-1005 is out for delivery."),
            AIMessage(content="Which order do you mean?"),
        ]
    )
    agent = build_agent(fake, store, log_path=str(tmp_path / "log.jsonl"))

    agent.invoke(
        {"messages": [HumanMessage(content="Where is QB-1005?")]},
        config={"configurable": {"thread_id": "thread-a"}},
    )
    agent.invoke(
        {"messages": [HumanMessage(content="What about that same order?")]},
        config={"configurable": {"thread_id": "thread-b"}},
    )

    second_call = fake.received_messages[-1]
    seen = " ".join(_content_text(m.content) for m in second_call)
    assert "Where is QB-1005?" not in seen
    assert "thread-a" not in seen.lower()


def test_R27a_cli_shows_tool_step_before_final_reply(monkeypatch, capsys, tmp_path: Path) -> None:
    """R27-a: CLI shows tool step while working and prints final reply after run."""
    from copilot.cli import main
    fake = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_order",
                        "args": {"order_id": "QB-1005"},
                        "id": "call_cli_1",
                    }
                ],
            ),
            AIMessage(content="Order QB-1005 is out for delivery."),
        ]
    )
    inputs = iter(["Where is QB-1005?", "exit"])

    monkeypatch.setattr(sys, "argv", ["copilot", "chat"])
    monkeypatch.setattr("copilot.cli.get_model", lambda: fake)
    monkeypatch.setattr("copilot.cli.Store", lambda data_dir="data", today=None: _make_store())
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    main()
    out = capsys.readouterr().out

    tool_pos = max(out.find("...using get_order"), out.find("tool: get_order"))
    reply_pos = out.find("Order QB-1005 is out for delivery.")
    assert tool_pos != -1
    assert reply_pos != -1
    assert tool_pos < reply_pos


def test_R27b_cli_new_starts_fresh_chat_with_confirmation(monkeypatch, capsys, tmp_path: Path) -> None:
    """R27-b: `new` starts a fresh chat and confirms it."""
    from copilot.cli import main
    fake = FakeChatModel(responses=[AIMessage(content="ok")])
    inputs = iter(["new", "exit"])

    monkeypatch.setattr(sys, "argv", ["copilot", "chat"])
    monkeypatch.setattr("copilot.cli.get_model", lambda: fake)
    monkeypatch.setattr("copilot.cli.Store", lambda data_dir="data", today=None: _make_store())
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    main()
    out = capsys.readouterr().out.lower()
    assert "started a new chat" in out


def test_R27c_cli_exit_ends_cleanly(monkeypatch, capsys) -> None:
    """R27-c: `exit` ends the chat command cleanly."""
    from copilot.cli import main
    fake = FakeChatModel(responses=[])
    inputs = iter(["exit"])

    monkeypatch.setattr(sys, "argv", ["copilot", "chat"])
    monkeypatch.setattr("copilot.cli.get_model", lambda: fake)
    monkeypatch.setattr("copilot.cli.Store", lambda data_dir="data", today=None: _make_store())
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    main()  # should return without raising
    out = capsys.readouterr().out
    assert isinstance(out, str)


def test_R28a_tool_error_apologizes_offers_ticket_and_chat_continues(tmp_path: Path) -> None:
    """R28-a: Tool failure leads to apology + ticket offer and chat continues."""
    store = _make_store()
    log_path = tmp_path / "log.jsonl"

    def boom(order_id: str) -> dict[str, object] | None:
        raise RuntimeError("db unavailable")

    store.get_order = boom  # type: ignore[method-assign]
    fake = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_order",
                        "args": {"order_id": "QB-1005"},
                        "id": "call_boom_1",
                    }
                ],
            ),
            AIMessage(
                content="Sorry, something went wrong while checking that. I can create a support ticket if you want."
            ),
            AIMessage(content="Sure, I can still help with something else."),
        ]
    )
    agent = build_agent(fake, store, log_path=str(log_path))
    config = {"configurable": {"thread_id": "t-r28a"}}

    result = agent.invoke(
        {"messages": [HumanMessage(content="Where is QB-1005?")]},
        config=config,
    )
    final = _content_text(result["messages"][-1].content).lower()
    assert "sorry" in final
    assert "ticket" in final

    result2 = agent.invoke(
        {"messages": [HumanMessage(content="Can you help with products?")]},
        config=config,
    )
    final2 = _content_text(result2["messages"][-1].content)
    assert len(final2.strip()) > 0

    # Agent-side logging also records tool/error events (L3b/L5).
    events = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(e.get("event") == "error" and e.get("level") == "ERROR" for e in events)
    assert any(e.get("event") == "tool_call" and e.get("tool") == "get_order" and e.get("ok") is False for e in events)


def test_L8a_cli_logs_prints_summary(monkeypatch, capsys, tmp_path: Path) -> None:
    """L8-a: `copilot logs` prints summary counts in readable form."""
    from copilot.cli import main
    log_path = tmp_path / "logs" / "copilot.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        {"time": "2026-12-21T10:00:00", "level": "INFO", "event": "message_in", "thread_id": "t1", "text": "hi", "chars": 2},
        {"time": "2026-12-21T10:00:01", "level": "INFO", "event": "message_out", "thread_id": "t1", "text": "hello"},
        {"time": "2026-12-21T10:00:02", "level": "INFO", "event": "tool_call", "thread_id": "t1", "tool": "get_order", "args": {"order_id": "QB-1001"}, "ok": True, "ms": 5},
        {"time": "2026-12-21T10:00:03", "level": "ERROR", "event": "error", "thread_id": "t1", "where": "tool", "error": "boom"},
    ]
    log_path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["copilot", "logs"])

    main()
    out = capsys.readouterr().out.lower()
    assert "messages_in" in out
    assert "messages_out" in out
    assert "tool_calls" in out
    assert "errors" in out
    assert "1" in out


def test_G8_cli_refund_approval_pause_and_resume(monkeypatch, capsys, tmp_path: Path) -> None:
    """G8: CLI pauses at the refund gate, collects staff approval, then resumes."""
    from copilot.cli import main

    store = _make_store()
    fake = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "issue_refund",
                        "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
                        "id": "call_cli_refund",
                    }
                ],
            ),
            AIMessage(content="Refund RF-0001 issued for QB-1001 item F-102."),
        ]
    )
    inputs = iter(["Refund QB-1001 F-102 damaged", "approve", "Approved by staff", "exit"])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["copilot", "chat"])
    monkeypatch.setattr("copilot.cli.get_model", lambda: fake)
    monkeypatch.setattr("copilot.cli.Store", lambda data_dir="data", today=None: store)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    main()
    out = capsys.readouterr().out

    assert "Refund approval required" in out
    assert "QB-1001" in out
    assert "Fresh milk" in out
    assert "Rs 520" in out
    assert "Refund RF-0001 issued" in out
    assert len(store.list_refunds()) == 1


def test_G8_cli_refund_rejection_politely_replies(monkeypatch, capsys, tmp_path: Path) -> None:
    """G8: CLI rejection resumes without executing the refund and replies politely."""
    from copilot.cli import main

    store = _make_store()
    fake = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "issue_refund",
                        "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
                        "id": "call_cli_reject",
                    }
                ],
            ),
            AIMessage(content="Sorry, the refund was not approved."),
        ]
    )
    inputs = iter(["Refund QB-1001 F-102 damaged", "reject", "Not confirmed", "exit"])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["copilot", "chat"])
    monkeypatch.setattr("copilot.cli.get_model", lambda: fake)
    monkeypatch.setattr("copilot.cli.Store", lambda data_dir="data", today=None: store)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    main()
    out = capsys.readouterr().out.lower()

    assert "refund approval required" in out
    assert "not approved" in out
    assert store.list_refunds() == []


def test_L8b_cli_logs_last_n_prints_readable_lines(monkeypatch, capsys, tmp_path: Path) -> None:
    """L8-b: `copilot logs --last N` prints last N log entries in readable form."""
    from copilot.cli import main
    log_path = tmp_path / "logs" / "copilot.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    events = []
    for i in range(3):
        events.append(
            {
                "time": f"2026-12-21T10:00:0{i}",
                "level": "INFO",
                "event": "message_in",
                "thread_id": "t1",
                "text": f"msg-{i}",
                "chars": 5,
            }
        )
    log_path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["copilot", "logs", "--last", "2"])

    main()
    out = capsys.readouterr().out
    assert "msg-1" in out
    assert "msg-2" in out
    assert "msg-0" not in out



