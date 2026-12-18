"""LangChain agent, tools, and prompt for QuickBasket Support Copilot."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import after_model, before_model, wrap_tool_call
from langchain.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from copilot.logs import log_event
from copilot.store import Store

TOOL_NAMES = ["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]

_DEFAULT_POLICIES = """QuickBasket policies:
- Use store tools for order/product/refund facts.
- Follow refund rules and staff processes.
- Delivery across Karachi 9:00 AM-9:00 PM.
"""


def _load_policies() -> str:
    candidates = [
        Path("data/policies.md"),
        Path(__file__).resolve().parent.parent / "data" / "policies.md",
    ]
    for path in candidates:
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
    return _DEFAULT_POLICIES


def _build_system_prompt(policies_text: str) -> str:
    return f"""You are the QuickBasket Support Copilot for QuickBasket, an online grocery and home store in Karachi.

## QuickBasket policies
{policies_text}

## How to behave
- Use tools for every order fact and never invent one.
- Check a refund before promising it or issuing it.
- Reply in the customer's language (English, Urdu, or Roman Urdu).
- Talk only about QuickBasket support topics (orders, products, delivery, refunds, tickets). If asked about anything unrelated, politely decline and offer QuickBasket help.
- Create a support ticket when you cannot solve a problem.
- If a tool fails or returns an error, apologize, explain briefly, and offer to create a ticket. Never crash or expose internal errors.
- Keep responses clear and helpful for support staff.
"""


def _json_result(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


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


def _thread_id_from_runtime(runtime: Any) -> str | None:
    try:
        config = getattr(runtime, "config", None) or {}
        configurable = config.get("configurable", {}) if isinstance(config, dict) else {}
        thread_id = configurable.get("thread_id")
        return str(thread_id) if thread_id is not None else None
    except Exception:
        return None


def build_agent(
    model: Any,
    store: Store,
    checkpointer: Any = None,
    log_path: str = "logs/copilot.jsonl",
) -> Any:
    """Build the QuickBasket support agent with 5 tools, prompt, memory, and logging."""
    policies_text = _load_policies()
    system_prompt = _build_system_prompt(policies_text)
    active_checkpointer = checkpointer if checkpointer is not None else InMemorySaver()
    log_path_str = str(log_path)
    seen_human_ids: set[str] = set()

    @tool("get_order")
    def get_order(order_id: str) -> str:
        """Look up a QuickBasket order by order ID.

        Use this when a customer asks about an order status, items, total, delivery, or notes.
        Args:
            order_id: Order ID in any common form (e.g. QB-1001, qb1001, #QB 1001).
        """
        result = store.get_order(order_id)
        if result is None:
            return _json_result({"found": False, "error": "Order not found.", "order_id": order_id})
        return _json_result({"found": True, "order": result})

    @tool("find_products")
    def find_products(query: str) -> str:
        """Search QuickBasket products by name or SKU.

        Use this when a customer asks about product availability, price, or catalog options.
        Args:
            query: Product name or SKU text to search for.
        """
        return _json_result({"products": store.find_products(query)})

    @tool("check_refund")
    def check_refund(order_id: str, sku: str, reason: str) -> str:
        """Check whether an order item is eligible for a refund and the refund amount.

        Use this before promising or issuing any refund.
        Args:
            order_id: Order ID containing the item.
            sku: Product SKU for the item line to refund.
            reason: Refund reason (damaged, wrong_item, missing, expired, not_working, changed_mind).
        """
        return _json_result(store.check_refund(order_id, sku, reason))

    @tool("issue_refund")
    def issue_refund(order_id: str, sku: str, reason: str) -> str:
        """Issue a refund for one eligible order item line.

        Use this only after checking eligibility. In Feature 2 this tool is callable directly.
        Args:
            order_id: Order ID containing the item.
            sku: Product SKU for the item line to refund.
            reason: Refund reason (damaged, wrong_item, missing, expired, not_working, changed_mind).
        """
        return _json_result(store.issue_refund(order_id, sku, reason))

    @tool("create_ticket")
    def create_ticket(summary: str, category: str, priority: str, order_id: str = "") -> str:
        """Create a support ticket for QuickBasket staff.

        Use this when the issue needs staff follow-up or cannot be resolved in chat.
        Args:
            summary: Short issue summary (1-200 chars).
            category: One of order_status, refund, delivery_problem, product_question, complaint, other.
            priority: One of low, normal, high, urgent.
            order_id: Optional related order ID (e.g. QB-1001). Leave empty if none.
        """
        normalized_order_id = order_id.strip() or None
        return _json_result(store.create_ticket(summary, category, priority, order_id=normalized_order_id))

    tools = [get_order, find_products, check_refund, issue_refund, create_ticket]

    @before_model
    def log_message_in(state: dict[str, Any], runtime: Any) -> None:
        messages = state.get("messages", [])
        if not messages:
            return None
        last = messages[-1]
        if getattr(last, "type", "") != "human":
            return None
        msg_id = str(getattr(last, "id", None) or f"human:{len(messages)}:{_message_text(getattr(last, 'content', ''))}")
        if msg_id in seen_human_ids:
            return None
        seen_human_ids.add(msg_id)
        text = _message_text(getattr(last, "content", ""))
        log_event(
            log_path_str,
            "message_in",
            level="INFO",
            thread_id=_thread_id_from_runtime(runtime),
            text=text,
            chars=len(text),
        )
        return None

    @after_model
    def log_message_out(state: dict[str, Any], runtime: Any) -> None:
        messages = state.get("messages", [])
        if not messages:
            return None
        last = messages[-1]
        if getattr(last, "type", "") != "ai":
            return None
        tool_calls = getattr(last, "tool_calls", None) or []
        if tool_calls:
            return None
        text = _message_text(getattr(last, "content", ""))
        log_event(
            log_path_str,
            "message_out",
            level="INFO",
            thread_id=_thread_id_from_runtime(runtime),
            text=text,
        )
        return None

    @wrap_tool_call
    def log_tool_calls(request, handler):
        thread_id = _thread_id_from_runtime(getattr(request, "runtime", None))
        name = request.tool_call.get("name", "")
        args = request.tool_call.get("args", {})
        start = time.perf_counter()
        try:
            result = handler(request)
            ms = int((time.perf_counter() - start) * 1000)
            ok = True
            if isinstance(result, ToolMessage):
                ok = getattr(result, "status", "success") != "error"
            log_event(
                log_path_str,
                "tool_call",
                level="INFO",
                thread_id=thread_id,
                tool=name,
                args=args,
                ok=ok,
                ms=ms,
            )
            if not ok:
                log_event(
                    log_path_str,
                    "error",
                    level="ERROR",
                    thread_id=thread_id,
                    where=f"tool:{name}",
                    error=str(getattr(result, "content", result))[:500],
                )
            return result
        except Exception as exc:  # noqa: BLE001
            ms = int((time.perf_counter() - start) * 1000)
            log_event(
                log_path_str,
                "tool_call",
                level="INFO",
                thread_id=thread_id,
                tool=name,
                args=args,
                ok=False,
                ms=ms,
            )
            log_event(
                log_path_str,
                "error",
                level="ERROR",
                thread_id=thread_id,
                where=f"tool:{name}",
                error=str(exc)[:500],
            )
            return ToolMessage(
                content=f"Tool error: {type(exc).__name__}: {exc}",
                tool_call_id=request.tool_call.get("id", ""),
                name=name,
                status="error",
            )

    return create_agent(
        model=model,
        tools=tools,
        system_prompt=system_prompt,
        middleware=[log_message_in, log_tool_calls, log_message_out],
        checkpointer=active_checkpointer,
    )
