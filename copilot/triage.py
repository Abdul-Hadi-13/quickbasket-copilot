"""Structured ticket triage and deterministic escalation rules (R19 to R23)."""

from __future__ import annotations

import re
from typing import Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from copilot.store import normalize_order_id

_TRIAGE_SYSTEM_PROMPT = (
    "You are QuickBasket's ticket triage classifier. "
    "Classify the customer message into the fixed TicketTriage schema: "
    "category (order_status, refund, delivery_problem, product_question, complaint, other), "
    "priority (low, normal, high, urgent), "
    "language (english, urdu, roman_urdu, mixed), "
    "order_id (QB-XXXX if present, otherwise null), "
    "summary (one concise line <= 120 characters), "
    "and needs_human (true if a human must handle it)."
)

_ORDER_IN_TEXT_RE = re.compile(r"(?<![A-Za-z0-9])#?\s*qb[ -]?(\d{4})(?!\d)", re.IGNORECASE)

_SAFETY_WORDS_RE = re.compile(
    r"\b(?:"
    r"fire|smoke|sparks?|shock|burn|burnt|poison(?:ing)?|vomit(?:ing)?|"
    r"sick|hospital|aag|dhuaan|dhuan|bimaar|bimar|ulti"
    r")\b",
    re.IGNORECASE,
)

_LEGAL_WORDS_RE = re.compile(
    r"(?:\b(?:lawyer|wakeel|court|police|legal|viral|facebook|tiktok)\b|\bsocial\s+media\b)",
    re.IGNORECASE,
)


class TicketTriage(BaseModel):
    """Structured triage classification for a single customer message."""

    category: Literal[
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    ]
    priority: Literal["low", "normal", "high", "urgent"]
    language: Literal["english", "urdu", "roman_urdu", "mixed"]
    order_id: str | None = Field(default=None)
    summary: str
    needs_human: bool


def _extract_order_id(text: str) -> str | None:
    match = _ORDER_IN_TEXT_RE.search(text)
    if not match:
        return None
    return f"QB-{match.group(1)}"


def apply_priority_rules(triage: TicketTriage, text: str) -> TicketTriage:
    """Apply deterministic R20-R23 rules to a TicketTriage result."""
    order_id = normalize_order_id(triage.order_id) if triage.order_id else None
    if order_id is None:
        order_id = _extract_order_id(text)

    priority = triage.priority
    needs_human = triage.needs_human

    if _SAFETY_WORDS_RE.search(text):
        priority = "urgent"
        needs_human = True
    elif _LEGAL_WORDS_RE.search(text):
        if priority != "urgent":
            priority = "high"
        needs_human = True

    clean_summary = " ".join(triage.summary.split())[:120]

    return triage.model_copy(
        update={
            "order_id": order_id,
            "priority": priority,
            "needs_human": needs_human,
            "summary": clean_summary,
        }
    )


def triage_message(text: str, model: BaseChatModel) -> TicketTriage:
    """Classify a customer message once with structured output, then apply R20-R23 rules."""
    structured = model.with_structured_output(TicketTriage)
    raw = structured.invoke(
        [
            SystemMessage(content=_TRIAGE_SYSTEM_PROMPT),
            HumanMessage(content=text),
        ]
    )
    triage = raw if isinstance(raw, TicketTriage) else TicketTriage.model_validate(raw)
    return apply_priority_rules(triage, text)
