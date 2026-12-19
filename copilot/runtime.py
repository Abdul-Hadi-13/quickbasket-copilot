"""In-memory runtime for web portals (reuses existing agent/store)."""

from __future__ import annotations

import threading
import uuid
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command

from copilot.agent import build_agent
from copilot.config import get_model, store_today
from copilot.store import Store


def _message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return str(content)


class Runtime:
    """Holds one store/agent and per-thread pending HITL state."""

    def __init__(self, model: Any = None, data_dir: str = "data", log_path: str = "logs/copilot.jsonl", today: str | None = None):
        self.store = Store(data_dir=data_dir, today=today or store_today())
        self.model = model or get_model()
        self.agent = build_agent(model=self.model, store=self.store, log_path=log_path)
        self.log_path = log_path
        self._lock = threading.Lock()
        self._pending: dict[str, dict[str, Any]] = {}

    def new_thread(self) -> str:
        return uuid.uuid4().hex

    def _config(self, thread_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    def _extract_interrupt(self, update: dict[str, Any]) -> dict[str, Any] | None:
        items = update.get("__interrupt__") or []
        if not items:
            return None
        item = items[0]
        value = getattr(item, "value", None)
        if isinstance(value, dict):
            return value
        if isinstance(item, dict):
            return item
        return None

    def _pending_payload(self, value: dict[str, Any]) -> dict[str, Any]:
        requests = value.get("action_requests") or []
        req = requests[0] if requests else {}
        args = req.get("args", {}) if isinstance(req, dict) else {}
        if not isinstance(args, dict):
            args = {}
        order_id = str(args.get("order_id", ""))
        sku = str(args.get("sku", ""))
        reason = str(args.get("reason", ""))
        amount = 0
        if order_id and sku:
            try:
                check = self.store.check_refund(order_id, sku, reason)
                amount = int(check.get("amount", 0) or 0)
            except Exception:  # noqa: BLE001
                amount = 0
        return {
            "tool": str(req.get("name", "issue_refund")) if isinstance(req, dict) else "issue_refund",
            "order_id": order_id,
            "sku": sku,
            "reason": reason,
            "amount": amount,
            "args": args,
            "description": str(req.get("description", "")) if isinstance(req, dict) else "",
            "action_requests": requests,
        }

    def list_pending_approvals(self) -> list[dict[str, Any]]:
        """Return all pending HITL approvals for the staff dashboard."""
        with self._lock:
            return [
                {"thread_id": tid, **self._pending_payload(value)}
                for tid, value in self._pending.items()
            ]

    def _run_stream(self, stream_input: Any, thread_id: str) -> dict[str, Any]:
        final_reply = ""
        tool_steps: list[dict[str, Any]] = []
        pending: dict[str, Any] | None = None
        for update in self.agent.stream(stream_input, config=self._config(thread_id), stream_mode="updates"):
            if not isinstance(update, dict):
                continue
            interrupt = self._extract_interrupt(update)
            if interrupt is not None:
                pending = interrupt
                continue
            for _node, payload in update.items():
                if not isinstance(payload, dict):
                    continue
                messages = payload.get("messages", [])
                if not isinstance(messages, list):
                    continue
                for msg in messages:
                    for call in (getattr(msg, "tool_calls", None) or []):
                        name = str(call.get("name", "tool"))
                        args = call.get("args", {})
                        if not isinstance(args, dict):
                            args = {"input": args}
                        tool_steps.append({"tool": name, "args": args})
                    if not (getattr(msg, "tool_calls", None) or []):
                        if isinstance(msg, AIMessage) or getattr(msg, "type", "") == "ai":
                            final_reply = _message_text(getattr(msg, "content", ""))
        result: dict[str, Any] = {
            "thread_id": thread_id,
            "reply": final_reply,
            "tool_steps": tool_steps,
            "pending_approval": None,
            "blocked": final_reply.startswith("Sorry, I can't help with that."),
        }
        if pending is not None:
            self._pending[thread_id] = pending
            result["pending_approval"] = self._pending_payload(pending)
            if not result["reply"]:
                result["reply"] = "Refund approval required / Refund ke liye staff ki manzoori zaroori hai."
        else:
            self._pending.pop(thread_id, None)
        return result

    def start_chat(self, message: str, thread_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            tid = thread_id or self.new_thread()
            if tid in self._pending:
                return {
                    "thread_id": tid,
                    "reply": "A refund approval is pending. Please approve or reject first. / Refund approval pending hai, pehle approve ya reject karein.",
                    "tool_steps": [],
                    "pending_approval": self._pending_payload(self._pending[tid]),
                    "blocked": False,
                }
            return self._run_stream({"messages": [HumanMessage(content=message)]}, tid)

    def resume_chat(self, thread_id: str, approve: bool, reason: str) -> dict[str, Any]:
        with self._lock:
            pending = self._pending.get(thread_id)
            if pending is None:
                return {
                    "thread_id": thread_id,
                    "reply": "No pending approval found. Session may have reset. / Koi pending approval nahi mila. Session reset ho sakta hai.",
                    "tool_steps": [],
                    "pending_approval": None,
                    "blocked": False,
                    "error": "no_pending_approval",
                }
            requests = pending.get("action_requests") or []
            decisions = []
            for req in requests:
                if not isinstance(req, dict):
                    continue
                decisions.append({
                    "type": "approve" if approve else "reject",
                    "name": str(req.get("name", "issue_refund")),
                    "reason": reason,
                    "message": reason,
                })
            if not decisions:
                decisions = [{"type": "approve" if approve else "reject", "reason": reason, "message": reason}]
            self._pending.pop(thread_id, None)
            return self._run_stream(Command(resume={"decisions": decisions}), thread_id)
