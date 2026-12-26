"""Contract-compatible ticket triage module (R19-R23, T6/X4)."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from copilot.tickets import _LEGAL_WORDS, _SAFETY_WORDS, detect_handover

_CATEGORIES = frozenset(
    {"order_status", "refund", "delivery_problem", "product_question", "complaint", "other"}
)
_PRIORITIES = ("low", "normal", "high", "urgent")
_LANGUAGES = frozenset({"english", "urdu", "roman_urdu", "mixed"})
_ORDER_ID_RE = re.compile(r"(?<![A-Za-z0-9])#?\s*qb[ -]?(\d{4})(?!\d)", re.IGNORECASE)


class TicketTriage(BaseModel):
    """Structured triage result for one customer message (R19)."""

    category: str = Field(default="other")
    priority: str = Field(default="normal")
    language: str = Field(default="english")
    order_id: str | None = Field(default=None)
    summary: str = Field(default="")
    needs_human: bool = Field(default=False)


def _rank(priority: str) -> int:
    return {"low": 0, "normal": 1, "high": 2, "urgent": 3}.get(priority, 1)


def _normalize_order_id(text: str) -> str | None:
    """Extract an order ID in canonical QB-1001 form (R20)."""
    match = _ORDER_ID_RE.search(text or "")
    return f"QB-{match.group(1)}" if match else None


def _has_word(text: str, words: tuple[str, ...]) -> bool:
    lowered = (text or "").lower()
    return any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", lowered) for w in words)


def apply_priority_rules(triage: TicketTriage, text: str) -> TicketTriage:
    """Return a new TicketTriage after applying R20 to R23 in plain Python."""
    result = triage.model_copy()
    if result.category not in _CATEGORIES:
        result.category = "other"
    if result.priority not in _PRIORITIES:
        result.priority = "normal"
    if result.language not in _LANGUAGES:
        result.language = "english"

    found_order = _normalize_order_id(text)
    given_order = _normalize_order_id(result.order_id or "")
    result.order_id = given_order or found_order

    # R21: safety words force urgent priority and human handling.
    if _has_word(text, _SAFETY_WORDS):
        result.priority = "urgent"
        result.needs_human = True
    # R22: legal/public complaint words force at least high and human handling.
    elif _has_word(text, _LEGAL_WORDS):
        if _rank(result.priority) < 2:
            result.priority = "high"
        result.needs_human = True
    if detect_handover(text) is not None:
        result.needs_human = True

    # R23: one-line summary, at most 120 characters.
    result.summary = re.sub(r"\s+", " ", (result.summary or "").strip())[:120]
    return result


def triage_message(text: str, model: Any) -> TicketTriage:
    """Run one structured-output triage call, then apply R20 to R23 (R19)."""
    structured = model.with_structured_output(TicketTriage)
    result = structured.invoke(text)
    if not isinstance(result, TicketTriage):
        result = TicketTriage.model_validate(result)
    return apply_priority_rules(result, text)
