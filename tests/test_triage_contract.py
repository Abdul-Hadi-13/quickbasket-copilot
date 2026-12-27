"""Offline tests for the contract-compatible triage module (R19-R23)."""

from __future__ import annotations

from copilot.cli import main
from copilot.triage import TicketTriage, apply_priority_rules, triage_message
from tests.fakes import FakeChatModel


def test_R19_triage_message_returns_structured_shape_in_one_model_call() -> None:
    """R19: structured output returns the exact TicketTriage shape with one model call."""
    model = FakeChatModel(
        responses=[
            TicketTriage(
                category="order_status",
                priority="normal",
                language="english",
                summary="Where is my order",
            )
        ]
    )
    result = triage_message("Where is my order QB-1001?", model)
    assert isinstance(result, TicketTriage)
    assert set(result.model_dump()) == {
        "category", "priority", "language", "order_id", "summary", "needs_human"
    }
    assert model.call_count == 1


def test_R20_order_id_always_canonical_or_none() -> None:
    """R20: order IDs are normalized to QB-1001 or None, even when the AI misses them."""
    base = TicketTriage(summary="Damaged item", order_id=None)
    assert apply_priority_rules(base, "Please help with #qb 1001").order_id == "QB-1001"
    assert apply_priority_rules(base, "Where is my parcel?").order_id is None
    assert apply_priority_rules(
        TicketTriage(order_id="qb1002", summary="Late"), "text"
    ).order_id == "QB-1002"


def test_R21_safety_words_force_urgent_and_human() -> None:
    """R21: safety words raise priority to urgent and set needs_human."""
    result = apply_priority_rules(TicketTriage(summary="Smoke in kitchen"), "There is smoke in the kitchen")
    assert result.priority == "urgent"
    assert result.needs_human is True


def test_R22_legal_words_force_at_least_high_and_human() -> None:
    """R22: legal/public complaint words raise priority to at least high and set needs_human."""
    result = apply_priority_rules(TicketTriage(priority="low", summary="Lawyer"), "I will call a lawyer")
    assert result.priority == "high"
    assert result.needs_human is True


def test_R23_summary_is_one_line_and_at_most_120_chars() -> None:
    """R23: summary is a one-line string capped at 120 characters."""
    result = apply_priority_rules(
        TicketTriage(summary="word " * 40 + "\nsecond line"), "hello"
    )
    assert len(result.summary) == 120
    assert "\n" not in result.summary


def test_TRIAGE_cli_triage_command_prints_json(monkeypatch, capsys) -> None:
    """CLI: `cli triage` prints the structured triage result offline."""
    monkeypatch.setattr(
        "copilot.cli.get_model",
        lambda: FakeChatModel(responses=[TicketTriage(summary="Late delivery")]),
    )
    main(["triage", "Where is QB-1001?"])
    import json

    payload = json.loads(capsys.readouterr().out)
    assert payload["order_id"] == "QB-1001"
    assert payload["summary"] == "Late delivery"
