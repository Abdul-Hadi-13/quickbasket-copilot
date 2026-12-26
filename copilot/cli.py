"""CLI for QuickBasket Support Copilot."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command

from copilot.agent import build_agent
from copilot.config import get_embeddings, get_model, get_vector_client, store_today
from copilot.knowledge import build_index
from copilot.logs import summarize_logs
from copilot.store import Store


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="copilot")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("chat", help="Start interactive support chat")
    sub.add_parser("rebuild-index", help="Rebuild the help center vector index")

    triage_parser = sub.add_parser("triage", help="Triage one customer message (R19-R23)")
    triage_parser.add_argument("message")

    logs_parser = sub.add_parser("logs", help="Show log summary or recent log lines")
    logs_parser.add_argument("--last", type=int, default=None, help="Show last N log lines")

    staff = sub.add_parser("staff", help="Staff ticket desk commands")
    staff_sub = staff.add_subparsers(dest="staff_command", required=True)
    staff_sub.add_parser("tickets", help="List open tickets")
    ticket_one = staff_sub.add_parser("ticket", help="Show one ticket")
    ticket_one.add_argument("ticket_id")
    reply = staff_sub.add_parser("reply", help="Reply to a ticket")
    reply.add_argument("ticket_id")
    reply.add_argument("text")
    status = staff_sub.add_parser("status", help="Change ticket status")
    status.add_argument("ticket_id")
    status.add_argument("status")
    approve = staff_sub.add_parser("approve", help="Approve a refund ticket")
    approve.add_argument("ticket_id")
    reject = staff_sub.add_parser("reject", help="Reject a refund ticket")
    reject.add_argument("ticket_id")
    reject.add_argument("reason")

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


def _interrupt_value(update: dict[str, Any]) -> dict[str, Any] | None:
    """Extract the HITL request from a stream `__interrupt__` update."""
    items = update.get("__interrupt__") or []
    if not isinstance(items, (list, tuple)) or not items:
        return None
    item = items[0]
    value = getattr(item, "value", None)
    if isinstance(value, dict):
        return value
    if isinstance(item, dict):
        return item
    return None


def _print_approval_request(value: dict[str, Any]) -> None:
    """Show the pending refund details from the HITL request to staff."""
    requests = value.get("action_requests") or []
    if not requests:
        print("\nRefund approval required.")
        return
    for request in requests:
        description = request.get("description") if isinstance(request, dict) else None
        if isinstance(description, str) and description.strip():
            print(f"\n{description.strip()}")
            continue
        args = request.get("args", {}) if isinstance(request, dict) else {}
        print(f"\nRefund approval required: {json.dumps(args, ensure_ascii=False)}")


def _ask_staff_decision() -> tuple[bool, str]:
    """Collect the staff approve/reject choice and reason without crashing on EOF."""
    try:
        choice = input("Approve this refund? (approve/reject): ").strip().lower()
        reason = input("Reason: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return False, "No staff decision provided"
    approve = choice.startswith("a")
    if not reason:
        reason = "Approved by staff" if approve else "No reason provided"
    return approve, reason


def _decision_payload(value: dict[str, Any], *, approve: bool, reason: str) -> dict[str, Any]:
    """Build the batched HITL resume payload for every pending refund request."""
    requests = value.get("action_requests") or []
    decisions: list[dict[str, str]] = []
    for request in requests:
        if not isinstance(request, dict):
            continue
        decisions.append(
            {
                "type": "approve" if approve else "reject",
                "name": str(request.get("name", "issue_refund")),
                "reason": reason,
                "message": reason,
            }
        )
    if not decisions:
        decisions.append({"type": "approve" if approve else "reject", "reason": reason, "message": reason})
    return {"decisions": decisions}


def _consume_updates(agent: Any, stream_input: Any, config: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """Read one stream, print tool steps, and return its reply or HITL request."""
    final_reply = ""
    for update in agent.stream(stream_input, config=config, stream_mode="updates"):
        if not isinstance(update, dict):
            continue
        pending = _interrupt_value(update)
        if pending is not None:
            return final_reply, pending
        for _node, payload in update.items():
            messages = payload.get("messages", []) if isinstance(payload, dict) else []
            if not isinstance(messages, list):
                continue
            for msg in messages:
                tool_calls = getattr(msg, "tool_calls", None) or []
                for call in tool_calls:
                    name = str(call.get("name", "tool"))
                    args = call.get("args", {})
                    if not isinstance(args, dict):
                        args = {"input": args}
                    _print_tool_step(name, args)
                if not tool_calls and isinstance(msg, AIMessage):
                    final_reply = _message_text(msg.content)
                elif not tool_calls and getattr(msg, "type", "") == "ai":
                    final_reply = _message_text(getattr(msg, "content", ""))
    return final_reply, None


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
        stream_input: Any = {"messages": [HumanMessage(content=text)]}
        try:
            while True:
                final_reply, pending = _consume_updates(agent, stream_input, config)
                if pending is None:
                    break
                _print_approval_request(pending)
                approve, reason = _ask_staff_decision()
                stream_input = Command(resume=_decision_payload(pending, approve=approve, reason=reason))
        except Exception as exc:  # noqa: BLE001
            final_reply = (
                "Sorry, something went wrong. I can help with QuickBasket orders, products, "
                "delivery, and refunds. If you want, I can create a support ticket."
            )
            # Keep chat alive; error details are logged by agent/tooling where possible.
            _ = exc

        if final_reply.strip():
            print(f"copilot> {final_reply}")


def _run_rebuild_index() -> dict[str, int]:
    """Clear and rebuild the configured help index, then print page/chunk counts."""
    embeddings = get_embeddings()
    client = get_vector_client()
    collection = os.getenv("PINECONE_INDEX", "quickbasket_help").strip() or "quickbasket_help"
    try:
        summary = build_index(client, embeddings, collection=collection, folder="data/help")
    except Exception as exc:  # noqa: BLE001
        print(f"Help index rebuild failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"Pages: {summary['pages']}, Chunks: {summary['chunks']}")
    return summary


def _run_staff(args: argparse.Namespace) -> None:
    from copilot.tickets import TicketDesk, approve_refund_ticket, reject_refund_ticket

    db_path = os.getenv("DB_PATH", "db/quickbasket.db")
    desk = TicketDesk(db_path=db_path, log_path=os.getenv("LOG_PATH", "logs/copilot.jsonl"))
    cmd = args.staff_command

    if cmd == "tickets":
        tickets = desk.open_tickets()
        if not tickets:
            print("No open tickets.")
            return
        for t in tickets:
            hours_left = t.get("hours_left")
            sla = "OVERDUE" if t.get("overdue") else (f"due in {hours_left}h" if hours_left is not None else "due -")
            print(f"{t['ticket_id']} [{t['priority']}] {t['status']} {sla} {t['reason']} - {t['summary']}")
        return

    if cmd == "ticket":
        t = desk.get(args.ticket_id)
        if t is None:
            print(f"Ticket not found: {args.ticket_id}")
            raise SystemExit(1)
        for k in ["ticket_id","customer_id","order_id","category","priority","status","reason","summary","chat_summary","created_at","updated_at","staff_reply","internal_note","sku","amount"]:
            print(f"{k}: {t.get(k)}")
        return

    if cmd == "reply":
        res = desk.reply(args.ticket_id, args.text)
        if not res.get("ok"):
            print(res.get("error", "Could not reply."))
            raise SystemExit(1)
        print(f"{args.ticket_id} replied. Status: waiting_on_customer")
        return

    if cmd == "status":
        res = desk.set_status(args.ticket_id, args.status)
        if not res.get("ok"):
            print(res.get("error", "Could not update status."))
            raise SystemExit(1)
        print(f"{args.ticket_id} status: {args.status}")
        return

    if cmd == "approve":
        store = Store(data_dir="data", today=store_today(), db_path=db_path)
        res = approve_refund_ticket(desk, store, args.ticket_id)
        if not res.get("ok"):
            print(res.get("error", "Could not approve refund."))
            raise SystemExit(1)
        print(f"Refund paid for {args.ticket_id}: {res.get('refund_id')} Rs {res.get('amount')}")
        return

    if cmd == "reject":
        res = reject_refund_ticket(desk, args.ticket_id, args.reason)
        if not res.get("ok"):
            print(res.get("error", "Could not reject ticket."))
            raise SystemExit(1)
        print(f"{args.ticket_id} rejected and resolved.")
        return

    raise SystemExit(f"Unknown staff command: {cmd}")


def _run_triage(message: str) -> dict[str, Any]:
    """Print structured triage for one message, falling back to rules if the model fails."""
    from copilot.triage import TicketTriage, apply_priority_rules, triage_message

    try:
        result = triage_message(message, get_model())
    except Exception:  # noqa: BLE001
        result = apply_priority_rules(TicketTriage(summary=message), message)
    payload = result.model_dump()
    print(json.dumps(payload, ensure_ascii=False))
    return payload


def main(argv: list[str] | None = None) -> None:
    """Run the QuickBasket copilot CLI."""
    args = _parse_args(argv)
    if args.command == "triage":
        _run_triage(args.message)
        return
    if args.command == "rebuild-index":
        _run_rebuild_index()
        return
    if args.command == "logs":
        _run_logs(last=args.last)
        return
    if args.command == "chat":
        _run_chat()
        return
    if args.command == "staff":
        _run_staff(args)
        return
    raise SystemExit(2)


if __name__ == "__main__":
    main()
