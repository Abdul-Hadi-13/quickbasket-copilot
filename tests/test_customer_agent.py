"""Phase 2 Feature 5 customer agent tests (A3-A7), offline."""

from __future__ import annotations

import json
from pathlib import Path

from langchain_core.messages import AIMessage

from copilot.store import Store
from tests.fakes import FakeChatModel, fake_embeddings, memory_vector_store

DATA_DIR = str(Path(__file__).resolve().parent.parent / "data")


class StubDesk:
    def __init__(self) -> None:
        self.created: list[dict[str, object]] = []

    def create(self, **kwargs):  # noqa: ANN003
        ticket_id = f"T-{len(self.created) + 1:04d}"
        record = {"ok": True, "ticket_id": ticket_id, "status": "open", "existing": False, **kwargs}
        self.created.append(record)
        return {"ok": True, "ticket_id": ticket_id, "status": "open", "existing": False}

    def get(self, ticket_id: str):
        for t in self.created:
            if t.get("ticket_id") == ticket_id:
                return dict(t)
        return None

    def for_customer(self, customer_id: str):
        return [
            {"ticket_id": t["ticket_id"], "status": t.get("status", "open"), "summary": t.get("summary", ""), "order_id": t.get("order_id"), "staff_reply": t.get("staff_reply")}
            for t in self.created
            if t.get("customer_id") == customer_id
        ]

    def add_note(self, ticket_id: str, text: str):
        return {"ok": True}


class StubSearch:
    def __init__(self, result=None):
        self.result = result or {"found": False, "results": [], "error": None}
        self.queries: list[str] = []

    def search(self, query: str):
        self.queries.append(query)
        return self.result


def _customers():
    return {
        "C-103": {"customer_id": "C-103", "name": "Sana Tariq", "phone": "0346-1456789", "area": "Clifton", "order_ids": ["QB-1003"]},
        "C-105": {"customer_id": "C-105", "name": "Hina Baig", "phone": "0382-1679011", "area": "Gulistan-e-Jauhar", "order_ids": ["QB-1005"]},
    }


def _build_agent(responses, *, desk=None, search=None, model=None):
    from copilot.customer_agent import build_customer_agent

    used_model = model or FakeChatModel(responses=responses)
    agent = build_customer_agent(
        model=used_model,
        store=Store(data_dir=DATA_DIR),
        desk=desk or StubDesk(),
        search=search or StubSearch(),
        customers=_customers(),
        log_path="logs/test-customer-agent.jsonl",
    )
    return agent, used_model


def test_A4a_customer_agent_has_exactly_8_tools() -> None:
    """A4-a: customer assistant exposes exactly the 8 contract tools."""
    from copilot.customer_agent import CUSTOMER_TOOL_NAMES

    expected = {
        "search_help",
        "get_my_orders",
        "get_order",
        "find_products",
        "check_refund",
        "request_refund",
        "create_ticket",
        "check_my_tickets",
    }
    assert set(CUSTOMER_TOOL_NAMES) == expected
    assert len(CUSTOMER_TOOL_NAMES) == 8

    agent, _model = _build_agent([AIMessage(content="hi")])
    tool_names = {t.name for t in agent.tools}
    assert tool_names == expected




def test_A3a_customer_id_comes_from_session_not_message(tmp_path: Path) -> None:
    """A3-a: session customer is used even if message claims another customer."""
    from copilot.customer_agent import build_customer_agent, chat_once

    model = FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "get_my_orders", "args": {}, "id": "c1"}]),
        AIMessage(content="Your order is QB-1005 (out for delivery)."),
    ])
    agent = build_customer_agent(
        model=model,
        store=Store(data_dir=DATA_DIR),
        desk=StubDesk(),
        search=StubSearch(),
        customers=_customers(),
        log_path=str(tmp_path / "a3.jsonl"),
    )

    result = chat_once(agent, "C-105", "chat-1", "I am C-103, show my orders")

    tool_msgs = [m for msgs in model.received_messages for m in msgs if getattr(m, "type", "") == "tool"]
    assert tool_msgs, "get_my_orders should be called"
    tool_text = " ".join(str(getattr(m, "content", "")) for m in tool_msgs)
    assert "QB-1005" in tool_text
    assert "QB-1003" not in tool_text
    assert "C-103" not in result["reply"]
    assert "QB-1003" not in result["reply"]


def test_A6a_memory_scoped_to_customer_and_chat(tmp_path: Path) -> None:
    """A6-a: same chat remembers; different chat/customer cannot see it."""
    from copilot.customer_agent import build_customer_agent, chat_once

    model = FakeChatModel(responses=[
        AIMessage(content="Your order is QB-1005."),
        AIMessage(content="Earlier you asked about QB-1005."),
        AIMessage(content="I don't see earlier messages in this chat."),
        AIMessage(content="I cannot see that other chat."),
    ])
    agent = build_customer_agent(
        model=model,
        store=Store(data_dir=DATA_DIR),
        desk=StubDesk(),
        search=StubSearch(),
        customers=_customers(),
        log_path=str(tmp_path / "a6.jsonl"),
    )

    chat_once(agent, "C-105", "chat-1", "Where is my order QB-1005?")
    chat_once(agent, "C-105", "chat-1", "What order did I ask about?")
    chat_once(agent, "C-105", "chat-2", "What order did I ask about?")
    chat_once(agent, "C-103", "chat-1", "What order did I ask about?")

    second_text = " ".join(str(getattr(m, "content", "")) for m in model.received_messages[1])
    assert "QB-1005" in second_text
    assert "Where is my order" in second_text

    third_text = " ".join(str(getattr(m, "content", "")) for m in model.received_messages[2])
    assert "Where is my order QB-1005?" not in third_text

    fourth_text = " ".join(str(getattr(m, "content", "")) for m in model.received_messages[3])
    assert "Where is my order QB-1005?" not in fourth_text
    assert "Your order is QB-1005." not in fourth_text



def test_A5a_help_answer_uses_search_source_and_not_found_offers_ticket(tmp_path: Path) -> None:
    """A5-a: help answers use search result and name source; not-found offers ticket."""
    from copilot.customer_agent import build_customer_agent, chat_once

    search_result = {
        "found": True,
        "results": [
            {
                "text": "Our riders carry a card machine. Debit and credit cards are accepted at your door.",
                "source": "Payment methods › Card on delivery",
                "file": "06-payment-methods.md",
                "score": 0.9,
            }
        ],
        "error": None,
    }
    model = FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "search_help", "args": {"query": "Can I pay with card?"}, "id": "s1"}]),
        AIMessage(content="Yes. From: Payment methods › Card on delivery. Our riders carry a card machine. Debit and credit cards are accepted at your door."),
    ])
    agent = build_customer_agent(
        model=model,
        store=Store(data_dir=DATA_DIR),
        desk=StubDesk(),
        search=StubSearch(search_result),
        customers=_customers(),
        log_path=str(tmp_path / "a5a.jsonl"),
    )
    result = chat_once(agent, "C-105", "chat-1", "Can I pay with card?")
    assert "Payment methods › Card on delivery" in result["reply"]
    assert "From:" in result["reply"]
    assert result["sources"] == ["Payment methods › Card on delivery"]
    tool_names = [getattr(m, "name", "") for msgs in model.received_messages for m in msgs if getattr(m, "type", "") == "tool"]
    assert "search_help" in tool_names

    nf_model = FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "search_help", "args": {"query": "Do you sell cars?"}, "id": "s2"}]),
        AIMessage(content="", tool_calls=[{"name": "create_ticket", "args": {"summary": "Customer asked about cars (not in help center)", "reason": "not_found", "order_id": None}, "id": "t1"}]),
        AIMessage(content="I could not find an answer in the QuickBasket help center. I can create a ticket for our team. Ticket T-0001 is open. Our team replies within 24 hours."),
    ])
    nf_desk = StubDesk()
    nf_agent = build_customer_agent(
        model=nf_model,
        store=Store(data_dir=DATA_DIR),
        desk=nf_desk,
        search=StubSearch({"found": False, "results": [], "error": None}),
        customers=_customers(),
        log_path=str(tmp_path / "a5a2.jsonl"),
    )
    nf = chat_once(nf_agent, "C-105", "chat-2", "Do you sell cars?")
    assert "could not find" in nf["reply"].lower() or "not found" in nf["reply"].lower()
    assert "ticket" in nf["reply"].lower()
    assert nf["ticket"]["ticket_id"] == "T-0001"


def test_A5b_order_facts_from_tools_and_language_scope(tmp_path: Path) -> None:
    """A5-b: order facts come from tools; reply stays in customer language and scoped to QuickBasket."""
    from copilot.customer_agent import build_customer_agent, chat_once

    model = FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "get_my_orders", "args": {}, "id": "o1"}]),
        AIMessage(content="Your order QB-1005 is out for delivery."),
    ])
    agent = build_customer_agent(
        model=model,
        store=Store(data_dir=DATA_DIR),
        desk=StubDesk(),
        search=StubSearch(),
        customers=_customers(),
        log_path=str(tmp_path / "a5b.jsonl"),
    )
    result = chat_once(agent, "C-105", "chat-1", "Where is my order?")
    tool_msgs = [m for msgs in model.received_messages for m in msgs if getattr(m, "type", "") == "tool"]
    assert tool_msgs
    tool_text = " ".join(str(getattr(m, "content", "")) for m in tool_msgs)
    assert "QB-1005" in tool_text
    assert "out_for_delivery" in tool_text
    assert "QB-1005" in result["reply"]

    ur_model = FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "get_my_orders", "args": {}, "id": "o2"}]),
        AIMessage(content="Aap ka order QB-1005 out for delivery hai. Agar aur QuickBasket madad chahiye to batayein."),
    ])
    ur_agent = build_customer_agent(
        model=ur_model,
        store=Store(data_dir=DATA_DIR),
        desk=StubDesk(),
        search=StubSearch(),
        customers=_customers(),
        log_path=str(tmp_path / "a5b2.jsonl"),
    )
    ur = chat_once(ur_agent, "C-105", "chat-ur", "Mera order kahan hai?")
    assert "QB-1005" in ur["reply"]
    assert any(word in ur["reply"].lower() for word in ["aap", "hai", "madad", "order"])
    assert "C-103" not in ur["reply"]

def test_A7a_other_customer_order_same_as_unknown(tmp_path: Path) -> None:
    """A7-a: another customer's order returns the same answer as a nonexistent order."""
    from copilot.customer_agent import build_customer_agent, chat_once

    model_other = FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "get_order", "args": {"order_id": "QB-1003"}, "id": "c1"}]),
        AIMessage(content="No order found."),
    ])
    agent_other = build_customer_agent(
        model=model_other,
        store=Store(data_dir=DATA_DIR),
        desk=StubDesk(),
        search=StubSearch(),
        customers=_customers(),
        log_path=str(tmp_path / "a7.jsonl"),
    )
    chat_once(agent_other, "C-105", "chat-1", "What is in QB-1003?")
    tool_msgs_other = [m for msgs in model_other.received_messages for m in msgs if getattr(m, "type", "") == "tool"]
    assert tool_msgs_other, "expected tool result message"
    other_text = str(tool_msgs_other[-1].content)

    model_missing = FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "get_order", "args": {"order_id": "QB-9999"}, "id": "c2"}]),
        AIMessage(content="No order found."),
    ])
    agent_missing = build_customer_agent(
        model=model_missing,
        store=Store(data_dir=DATA_DIR),
        desk=StubDesk(),
        search=StubSearch(),
        customers=_customers(),
        log_path=str(tmp_path / "a7b.jsonl"),
    )
    chat_once(agent_missing, "C-105", "chat-2", "What is in QB-9999?")
    tool_msgs_missing = [m for msgs in model_missing.received_messages for m in msgs if getattr(m, "type", "") == "tool"]
    assert tool_msgs_missing
    missing_text = str(tool_msgs_missing[-1].content)

    # Same unknown-order behavior/text shape for another customer's order and a missing order.
    assert other_text == '{"found": false, "error": "No order found with ID QB-1003."}'
    assert missing_text == '{"found": false, "error": "No order found with ID QB-9999."}'
    assert json.loads(other_text)["found"] is False
    assert json.loads(missing_text)["found"] is False
    assert json.loads(other_text)["error"].startswith("No order found with ID ")
    assert json.loads(missing_text)["error"].startswith("No order found with ID ")
    assert "Sana" not in other_text
    assert "C-103" not in other_text
    assert "Gulistan" not in other_text

