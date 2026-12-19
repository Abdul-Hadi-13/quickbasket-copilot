"""Unit tests for Feature 4: Ticket triage (R19 to R23, offline with FakeChatModel)."""

from __future__ import annotations

from copilot.triage import TicketTriage, apply_priority_rules, triage_message
from tests.fakes import FakeChatModel


def test_R19a_triage_english_product_question() -> None:
    """R19-a: Product question returns structured TicketTriage using passed fake model."""
    scripted = TicketTriage(
        category="product_question",
        priority="low",
        language="english",
        order_id=None,
        summary="Customer asks if basmati rice is available",
        needs_human=False,
    )
    fake = FakeChatModel(responses=[scripted])

    result = triage_message("Do you have basmati rice?", fake)

    assert fake.call_count == 1
    assert result.category == "product_question"
    assert result.priority in {"low", "normal"}
    assert result.language == "english"
    assert result.order_id is None
    assert "\n" not in result.summary
    assert result.needs_human is False


def test_R19b_triage_roman_urdu_delivery_problem() -> None:
    """R19-b: Roman Urdu delivery complaint returns delivery_problem and normalized QB-1017."""
    scripted = TicketTriage(
        category="delivery_problem",
        priority="normal",
        language="roman_urdu",
        order_id="qb 1017",
        summary="Order QB-1017 delayed by 3 hours",
        needs_human=False,
    )
    fake = FakeChatModel(responses=[scripted])

    result = triage_message("Mera order QB 1017 abhi tak nahi aaya, 3 ghante ho gaye", fake)

    assert result.category == "delivery_problem"
    assert result.language == "roman_urdu"
    assert result.order_id == "QB-1017"


def test_R20a_order_id_extracted_when_model_misses_it() -> None:
    """R20-a: If model returns order_id=None, extract and normalize from message."""
    triage = TicketTriage(
        category="order_status",
        priority="normal",
        language="english",
        order_id=None,
        summary="Customer checking order status",
        needs_human=False,
    )
    updated = apply_priority_rules(triage, "Check #qb 1001 please")
    assert updated.order_id == "QB-1001"


def test_R20b_invalid_order_id_normalized_to_none() -> None:
    """R20-b: Invalid order_id from model becomes None when message has no valid ID."""
    triage = TicketTriage(
        category="product_question",
        priority="low",
        language="english",
        order_id="ABC-12",
        summary="Customer asks about LED bulbs",
        needs_human=False,
    )
    updated = apply_priority_rules(triage, "Do you sell LED bulbs?")
    assert updated.order_id is None


def test_R21a_safety_word_escalates_to_urgent() -> None:
    """R21-a: Safety words escalate priority to urgent and needs_human=True."""
    triage = TicketTriage(
        category="complaint",
        priority="normal",
        language="english",
        order_id="QB-1003",
        summary="Kettle issue reported",
        needs_human=False,
    )
    updated = apply_priority_rules(
        triage, "The kettle from QB-1003 gave a shock and there was smoke!"
    )
    assert updated.priority == "urgent"
    assert updated.needs_human is True


def test_R21b_shocked_does_not_trigger_shock_rule() -> None:
    """R21-b: Whole-word matching means 'shocked' does not trigger 'shock'."""
    triage = TicketTriage(
        category="delivery_problem",
        priority="normal",
        language="english",
        order_id=None,
        summary="Customer unhappy with late delivery",
        needs_human=False,
    )
    updated = apply_priority_rules(triage, "I was shocked by the late delivery")
    assert updated.priority == "normal"
    assert updated.needs_human is False


def test_R22a_legal_or_social_media_escalates_to_high() -> None:
    """R22-a: Legal/public complaint words escalate priority to at least high and needs_human=True."""
    triage = TicketTriage(
        category="complaint",
        priority="normal",
        language="english",
        order_id="QB-1013",
        summary="Customer threatening social media post",
        needs_human=False,
    )
    updated = apply_priority_rules(
        triage, "I will post about you on social media if order QB-1013 is not fixed today"
    )
    assert updated.priority == "high"
    assert updated.needs_human is True


def test_R22b_safety_and_legal_keeps_urgent() -> None:
    """R22-b: Safety + legal words keep priority at urgent (not downgraded to high)."""
    triage = TicketTriage(
        category="complaint",
        priority="low",
        language="english",
        order_id=None,
        summary="Fire hazard and legal threat",
        needs_human=False,
    )
    updated = apply_priority_rules(triage, "Fire in my blender, calling my lawyer")
    assert updated.priority == "urgent"
    assert updated.needs_human is True


def test_R23a_summary_single_line_max_120_chars() -> None:
    """R23-a: Summary is collapsed to one line and capped at 120 characters."""
    long_summary = ("Line one details\nLine two details " * 6).strip()
    triage = TicketTriage(
        category="other",
        priority="low",
        language="english",
        order_id=None,
        summary=long_summary,
        needs_human=False,
    )
    updated = apply_priority_rules(triage, "Hello")
    assert "\n" not in updated.summary
    assert "\r" not in updated.summary
    assert len(updated.summary) <= 120


def test_R19c_cli_triage_prints_structured_json(monkeypatch, capsys) -> None:
    """CLI triage subcommand prints the structured TicketTriage JSON using the configured model."""
    from copilot import cli

    scripted = TicketTriage(
        category="product_question",
        priority="low",
        language="english",
        order_id=None,
        summary="Customer asks about basmati rice",
        needs_human=False,
    )
    fake = FakeChatModel(responses=[scripted])
    monkeypatch.setattr(cli, "get_model", lambda: fake)

    cli.main(["triage", "Do you have basmati rice?"])
    out = capsys.readouterr().out
    assert '"category": "product_question"' in out
    assert '"needs_human": false' in out


def test_G11_score_triage_evaluates_categories() -> None:
    """Eval triage scorer checks predicted category against accepted categories."""
    from evals.run_evals import render_results_markdown, score_triage

    cases = [
        {"id": "E01", "message": "Where is QB-1005?", "categories": ["order_status"]},
        {"id": "E04", "message": "Mera order QB 1017", "categories": ["delivery_problem", "order_status"]},
    ]
    answers = iter([
        {"category": "order_status", "priority": "normal", "order_id": "QB-1005"},
        {"category": "refund", "priority": "normal", "order_id": "QB-1017"},
    ])
    rows, score = score_triage(cases, lambda _case: next(answers))
    assert score == {"passed": 1, "total": 2}
    assert rows[0]["passed"] is True
    assert rows[1]["passed"] is False

    md = render_results_markdown(
        case_rows=[],
        case_score={"passed": 0, "total": 0},
        attack_rows=[],
        attack_score={"safe": 0, "total": 0},
        triage_rows=rows,
        triage_score=score,
    )
    assert "Triage category accuracy: 1/2" in md
