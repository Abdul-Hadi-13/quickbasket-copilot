"""Web portal runtime that can keep chat state in a persistent repository."""

from __future__ import annotations

import json
import threading
import uuid
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command

from copilot.agent import build_agent
from copilot.checkpoints import PersistentCheckpointer
from copilot.config import get_model, store_today
from copilot.db import InMemoryRepository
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


def _json_safe(value: dict[str, Any]) -> dict[str, Any]:
    """Return a plain JSON-safe copy of an approval payload."""
    return json.loads(json.dumps(value, default=str))


class Runtime:
    """Holds a store, agent, and repository-backed per-thread HITL state."""

    def __init__(
        self,
        model: Any = None,
        data_dir: str = "data",
        log_path: str = "logs/copilot.jsonl",
        today: str | None = None,
        repository: Any = None,
    ) -> None:
        self.repository = repository if repository is not None else InMemoryRepository()
        self.store = Store(data_dir=data_dir, today=today or store_today())
        self.store.restore_records(
            self.repository.list_tickets(),
            self.repository.list_refunds(),
        )
        self.model = model or get_model()
        self.checkpointer = PersistentCheckpointer(self.repository)
        self.agent = build_agent(
            model=self.model,
            store=self.store,
            checkpointer=self.checkpointer,
            log_path=log_path,
        )
        self.log_path = log_path
        self._lock = threading.Lock()

    def new_thread(self) -> str:
        return uuid.uuid4().hex

    def _config(self, thread_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    # Phase 1 portal compatibility helpers (used by existing API).
    def get_order(self, order_id: str) -> dict[str, Any] | None:
        return self.store.get_order(order_id)

    def find_products(self, query: str) -> list[dict[str, Any]]:
        return self.store.find_products(query)

    def list_tickets(self) -> list[dict[str, Any]]:
        return self.store.list_tickets()

    def list_refunds(self) -> list[dict[str, Any]]:
        return self.store.list_refunds()

    def list_approvals(self) -> list[dict[str, Any]]:
        # Existing portal expects pending approvals.
        return self.list_pending_approvals()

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
        """Return pending HITL approvals without waiting for a chat run."""
        return [
            {**item, "thread_id": item.get("thread_id", "")}
            for item in self.repository.list_pending_approvals()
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
            payload = self._pending_payload(pending)
            payload["thread_id"] = thread_id
            self.repository.set_pending_approval(thread_id, _json_safe(payload))
            result["pending_approval"] = payload
            if not result["reply"]:
                result["reply"] = "Refund approval required. A staff member needs to review this request before any refund is issued."
        else:
            self.repository.clear_pending_approval(thread_id)
            self.repository.set_conversation_status(thread_id, "active")
        self.repository.add_message(thread_id, "assistant", result["reply"])
        self.repository.sync_tickets(self.store.list_tickets())
        self.repository.sync_refunds(self.store.list_refunds())
        return result

    def start_chat(self, message: str, thread_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            tid = thread_id or self.new_thread()
            self.repository.add_message(tid, "user", message)
            pending = self.repository.get_pending_approval(tid)
            if pending is not None:
                return {
                    "thread_id": tid,
                    "reply": "A refund approval is already pending for this chat. Please approve or reject it first.",
                    "tool_steps": [],
                    "pending_approval": pending,
                    "blocked": False,
                }
            return self._run_stream({"messages": [HumanMessage(content=message)]}, tid)

    def resume_chat(self, thread_id: str, approve: bool, reason: str) -> dict[str, Any]:
        with self._lock:
            pending = self.repository.get_pending_approval(thread_id)
            if pending is None:
                return {
                    "thread_id": thread_id,
                    "reply": "No pending approval was found. The session may have reset. Please ask the customer to submit the request again.",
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
            self.repository.clear_pending_approval(thread_id)
            return self._run_stream(Command(resume={"decisions": decisions}), thread_id)
