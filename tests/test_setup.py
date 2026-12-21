"""Setup tests for S1-S7 (offline, using tests/fakes.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool

from copilot.config import ConfigError, get_model, store_today
from tests.fakes import FakeChatModel

ROOT = Path(__file__).resolve().parent.parent


def test_S7a_data_files_load() -> None:
    """Data files load with 25 orders, 20 products, and non-empty policies."""
    orders = json.loads((ROOT / "data" / "orders.json").read_text(encoding="utf-8"))
    products = json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))
    policies = (ROOT / "data" / "policies.md").read_text(encoding="utf-8")

    assert len(orders) == 25
    assert len(products) == 20
    assert len(policies.strip()) > 0


def test_S7b_fake_model_works_inside_create_agent() -> None:
    """FakeChatModel executes a scripted tool call inside LangChain create_agent."""
    called_with: list[str] = []

    @tool
    def lookup_sample(order_id: str) -> str:
        """Look up a sample order ID for setup verification."""
        called_with.append(order_id)
        return f"Order {order_id}: delivered"

    fake = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "lookup_sample",
                        "args": {"order_id": "QB-1001"},
                        "id": "call_1",
                    }
                ],
            ),
            AIMessage(content="Order QB-1001 is delivered."),
        ]
    )

    agent = create_agent(model=fake, tools=[lookup_sample])
    result = agent.invoke({"messages": [HumanMessage(content="Check QB-1001")]})

    assert called_with == ["QB-1001"]
    assert fake.call_count == 2
    assert any(
        isinstance(m, ToolMessage) and "Order QB-1001: delivered" in str(m.content)
        for m in result["messages"]
    )
    assert result["messages"][-1].content == "Order QB-1001 is delivered."


def test_S7c_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings are read from environment variables and missing key fails clearly."""
    monkeypatch.setattr("copilot.config.load_dotenv", lambda: None)
    monkeypatch.setenv("STORE_TODAY", "2026-12-21")
    monkeypatch.setenv("GROQ_API_KEY", "fake-test-key")
    monkeypatch.setenv("MODEL", "groq:llama-3.3-70b-versatile")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "30")

    assert store_today() == "2026-12-21"

    captured: dict[str, object] = {}

    def fake_init_chat_model(model_name: str, **kwargs: object) -> FakeChatModel:
        captured["model_name"] = model_name
        captured["kwargs"] = kwargs
        return FakeChatModel()

    monkeypatch.setattr("copilot.config.init_chat_model", fake_init_chat_model)
    model = get_model()

    assert isinstance(model, FakeChatModel)
    assert captured["model_name"] == "groq:llama-3.3-70b-versatile"
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert "temperature" not in kwargs
    assert kwargs["max_retries"] == 3
    assert kwargs["api_key"] == "fake-test-key"
    assert kwargs["rate_limiter"] is not None

    monkeypatch.setenv("GROQ_API_KEY", "")
    with pytest.raises(ConfigError, match="GROQ_API_KEY"):
        get_model()
