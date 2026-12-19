"""FastAPI backend for QuickBasket Support Copilot (Customer & Staff Portals)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from pydantic import BaseModel, Field

from copilot.agent import build_agent
from copilot.config import get_model, store_today
from copilot.db import InMemoryRepository, NeonRepository, get_repository
from copilot.logs import summarize_logs
from copilot.store import Store, normalize_order_id

_BLOCKED_REPLY = (
    "Sorry, I can't help with that. "
    "I can help with your QuickBasket orders, products, delivery and refunds."
)

_DEFAULT_DATA_DIR = str(Path(__file__).resolve().parent.parent / "data")


class ChatRequest(BaseModel):
    """Incoming customer chat message."""

    thread_id: str = Field(min_length=1)
    message: str


class ApproveRequest(BaseModel):
    """Staff approval or rejection decision for a pending refund."""

    thread_id: str = Field(min_length=1)
    decision: Literal["approve", "reject"]
    reason: str = ""


def _extract_interrupt(result: dict[str, Any]) -> dict[str, Any] | None:
    interrupts = result.get("__interrupt__") or []
    for item in interrupts:
        value = getattr(item, "value", None)
        if isinstance(value, dict):
            return value
        if isinstance(item, dict):
            return item
    return None


def _final_reply_text(result: dict[str, Any]) -> str:
    for msg in reversed(result.get("messages", [])):
        if getattr(msg, "type", "") == "ai" and not (getattr(msg, "tool_calls", None) or []):
            content = getattr(msg, "content", "")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return "\n".join(
                    part.get("text", "")
                    for part in content
                    if isinstance(part, dict) and isinstance(part.get("text"), str)
                )
    return ""


def _decision_payload(value: dict[str, Any], *, approve: bool, reason: str) -> dict[str, Any]:
    requests = value.get("action_requests") or []
    decisions: list[dict[str, str]] = []
    for req in requests:
        if not isinstance(req, dict):
            continue
        decisions.append(
            {
                "type": "approve" if approve else "reject",
                "name": str(req.get("name", "issue_refund")),
                "reason": reason,
                "message": reason,
            }
        )
    if not decisions:
        decisions.append(
            {"type": "approve" if approve else "reject", "reason": reason, "message": reason}
        )
    return {"decisions": decisions}


def _build_approval_info(
    thread_id: str, raw_interrupt: dict[str, Any], store: Store
) -> dict[str, Any]:
    requests = raw_interrupt.get("action_requests") or []
    first = requests[0] if requests and isinstance(requests[0], dict) else {}
    args = first.get("args", {}) if isinstance(first.get("args"), dict) else {}
    raw_order_id = str(args.get("order_id", ""))
    order_id = normalize_order_id(raw_order_id) or raw_order_id
    sku = str(args.get("sku", ""))
    reason = str(args.get("reason", ""))
    check = store.check_refund(order_id, sku, reason) if order_id and sku else {"amount": 0}
    return {
        "thread_id": thread_id,
        "tool": str(first.get("name", "issue_refund")),
        "order_id": order_id,
        "sku": sku,
        "reason": reason,
        "amount": int(check.get("amount", 0)),
        "raw_interrupt": raw_interrupt,
    }


def create_app(
    *,
    model: Any | None = None,
    store: Store | None = None,
    repo: InMemoryRepository | NeonRepository | None = None,
    log_path: str = "logs/copilot.jsonl",
) -> FastAPI:
    """Create and configure the QuickBasket FastAPI application."""
    app = FastAPI(title="QuickBasket Support Copilot API", version="1.0.0")

    active_store = store if store is not None else Store(data_dir=_DEFAULT_DATA_DIR, today=store_today())
    active_repo = repo if repo is not None else get_repository()
    state: dict[str, Any] = {"agent": None}

    def _get_agent() -> Any:
        if state["agent"] is None:
            active_model = model if model is not None else get_model()
            state["agent"] = build_agent(
                model=active_model,
                store=active_store,
                log_path=log_path,
            )
        return state["agent"]

    def _sync_store() -> None:
        active_repo.sync_tickets(active_store.list_tickets())
        active_repo.sync_refunds(active_store.list_refunds())

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/chat")
    def chat(req: ChatRequest) -> dict[str, Any]:
        thread_id = req.thread_id.strip()
        if not thread_id:
            raise HTTPException(status_code=422, detail="thread_id must not be empty.")

        active_repo.add_message(thread_id, "customer", req.message, status="active")
        agent = _get_agent()
        config = {"configurable": {"thread_id": thread_id}}
        result = agent.invoke({"messages": [HumanMessage(content=req.message)]}, config=config)
        _sync_store()

        raw_interrupt = _extract_interrupt(result)
        if raw_interrupt is not None:
            approval = _build_approval_info(thread_id, raw_interrupt, active_store)
            active_repo.set_pending_approval(thread_id, approval)
            review_msg = (
                f"Your refund request for order {approval['order_id']} ({approval['sku']}) "
                "has been submitted for staff review."
            )
            active_repo.add_message(thread_id, "assistant", review_msg, status="approval_required")
            return {
                "thread_id": thread_id,
                "status": "approval_required",
                "reply": review_msg,
                "approval": {k: v for k, v in approval.items() if k != "raw_interrupt"},
            }

        reply = _final_reply_text(result)
        is_blocked = reply.strip() == _BLOCKED_REPLY
        status = "blocked" if is_blocked else "reply"
        active_repo.add_message(thread_id, "assistant", reply, status=status)
        return {
            "thread_id": thread_id,
            "status": status,
            "reply": reply,
        }

    @app.post("/approve")
    def approve(req: ApproveRequest) -> dict[str, Any]:
        thread_id = req.thread_id.strip()
        pending = active_repo.get_pending_approval(thread_id)
        if pending is None:
            raise HTTPException(status_code=404, detail="No pending approval for this thread_id.")

        reason = req.reason.strip() or (
            "Approved by staff" if req.decision == "approve" else "Rejected by staff"
        )

        agent = _get_agent()
        config = {"configurable": {"thread_id": thread_id}}
        payload = _decision_payload(
            pending["raw_interrupt"],
            approve=(req.decision == "approve"),
            reason=reason,
        )
        result = agent.invoke(Command(resume=payload), config=config)
        active_repo.clear_pending_approval(thread_id)
        _sync_store()

        reply = _final_reply_text(result)
        active_repo.add_message(thread_id, "assistant", reply, status="reply")
        return {
            "thread_id": thread_id,
            "status": "reply",
            "reply": reply,
        }

    @app.get("/tickets")
    def get_tickets() -> dict[str, Any]:
        _sync_store()
        return {"tickets": active_repo.list_tickets()}

    @app.get("/refunds")
    def get_refunds() -> dict[str, Any]:
        _sync_store()
        return {"refunds": active_repo.list_refunds()}

    @app.get("/logs/summary")
    def get_logs_summary() -> dict[str, int]:
        return summarize_logs(log_path)

    @app.get("/approvals")
    def get_approvals() -> dict[str, Any]:
        return {"approvals": active_repo.list_pending_approvals()}

    @app.get("/conversations")
    def get_conversations() -> dict[str, Any]:
        return {"conversations": active_repo.list_conversations()}

    @app.get("/conversations/{thread_id}")
    def get_conversation(thread_id: str) -> dict[str, Any]:
        convo = active_repo.get_conversation(thread_id)
        if convo is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return convo

    return app


app = create_app()
