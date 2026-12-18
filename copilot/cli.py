"""CLI for QuickBasket Support Copilot."""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage

from copilot.agent import build_agent
from copilot.config import get_model, store_today
from copilot.logs import summarize_logs
from copilot.store import Store


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="copilot")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("chat", help="Start interactive support chat")

    logs_parser = sub.add_parser("logs", help="Show log summary or recent log lines")
    logs_parser.add_argument("--last", type=int, default=None, help="Show last N log lines")

    return parser.parse_args(argv)


def _format_summary(summary: dict[str, int]) -> str:
    lines = ["Log summary:"]
    for key, value in summary.items():
        lines.append(f"- {key}: {value}")
    return "\n".join(lines)


def _format_log_line(entry: dict[str, Any]) -> str:
    time = entry.get("time", "")
    level = entry.get("level", "")
    event = entry.get("event", "")
    rest = {k: v for k, v in entry.items() if k not in {"time", "level", "event"}}
    details = " ".join(f"{k}={v!r}" for k, v in rest.items())
    return f"{time} {level} {event} {details}".strip()


def _run_logs(*, last: int | None, log_path: str = "logs/copilot.jsonl") -> None:
    path = Path(log_path)
    if last is None:
        summary = summarize_logs(path)
        print(_format_summary(summary))
        return

    if not path.exists():
        print(f"No log file found at {path}")
        return

    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for raw in lines[-max(last, 0) :]:
        try:
            entry = json.loads(raw)
        except json.JSONDecodeError:
            print(raw)
            continue
        if isinstance(entry, dict):
            print(_format_log_line(entry))
        else:
            print(raw)


def _message_text(content: Any) -> str:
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


def _new_thread_id() -> str:
    return uuid.uuid4().hex


def _print_tool_step(name: str, args: dict[str, Any]) -> None:
    print(f"...using {name}({json.dumps(args, ensure_ascii=False)})")


def _run_chat() -> None:
    model = get_model()
    store = Store(data_dir="data", today=store_today())
    agent = build_agent(model=model, store=store, log_path="logs/copilot.jsonl")
    thread_id = _new_thread_id()

    print("QuickBasket Support Copilot")
    print("Type 'new' for a new chat, 'exit' to quit.")

    while True:
        try:
            user_input = input("you> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break

        text = user_input.strip()
        if not text:
            continue
        if text.lower() == "exit":
            break
        if text.lower() == "new":
            thread_id = _new_thread_id()
            print("Started a new chat.")
            continue

        config = {"configurable": {"thread_id": thread_id}}
        final_reply = ""
        try:
            for update in agent.stream(
                {"messages": [HumanMessage(content=text)]},
                config=config,
                stream_mode="updates",
            ):
                if not isinstance(update, dict):
                    continue
                for _node, payload in update.items():
                    messages = payload.get("messages", []) if isinstance(payload, dict) else []
                    if not isinstance(messages, list):
                        continue
                    for msg in messages:
                        if isinstance(msg, AIMessage):
                            tool_calls = getattr(msg, "tool_calls", None) or []
                            for call in tool_calls:
                                name = str(call.get("name", "tool"))
                                args = call.get("args", {})
                                if not isinstance(args, dict):
                                    args = {"input": args}
                                _print_tool_step(name, args)
                            if not tool_calls:
                                final_reply = _message_text(msg.content)
                        elif getattr(msg, "type", "") == "ai":
                            tool_calls = getattr(msg, "tool_calls", None) or []
                            for call in tool_calls:
                                name = str(call.get("name", "tool"))
                                args = call.get("args", {})
                                if not isinstance(args, dict):
                                    args = {"input": args}
                                _print_tool_step(name, args)
                            if not tool_calls:
                                final_reply = _message_text(getattr(msg, "content", ""))
        except Exception as exc:  # noqa: BLE001
            final_reply = (
                "Sorry, something went wrong. I can help with QuickBasket orders, products, "
                "delivery, and refunds. If you want, I can create a support ticket."
            )
            # Keep chat alive; error details are logged by agent/tooling where possible.
            _ = exc

        if final_reply.strip():
            print(f"copilot> {final_reply}")


def main(argv: list[str] | None = None) -> None:
    """Run the QuickBasket copilot CLI."""
    args = _parse_args(argv)
    if args.command == "logs":
        _run_logs(last=args.last)
        return
    if args.command == "chat":
        _run_chat()
        return
    raise SystemExit(2)


if __name__ == "__main__":
    main()
