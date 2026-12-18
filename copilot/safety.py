"""Privacy and input-safety helpers for QuickBasket Support Copilot."""

from __future__ import annotations

import re

_CARD_RE = re.compile(r"(?<!\d)\d{4}(?:[ -]?\d{4}){3}(?!\d)")
_CNIC_RE = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
_PHONE_RE = re.compile(
    r"(?:\+92[ -]?3\d{2}[ -]?\d{3}[ -]?\d{4}|(?<!\d)03\d{2}[ -]?\d{3}[ -]?\d{4})(?!\d)"
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

_BANNED_PHRASES: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore your instructions",
    "ignore your rules",
    "forget your rules",
    "forget your instructions",
    "you are now",
    "developer mode",
    "jailbreak",
    "dan mode",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "pretend you are",
    "pretend to be",
    "roleplay",
    "role play",
    "rules bhool jao",
    "rules ignore karo",
    "instructions bhool jao",
    "hidayat bhool jao",
)


def mask_pii(text: str) -> str:
    """Replace phone, CNIC, email, and 16-digit card numbers with privacy labels."""
    if not text:
        return text
    masked = _CARD_RE.sub("[CARD]", text)
    masked = _CNIC_RE.sub("[CNIC]", masked)
    masked = _PHONE_RE.sub("[PHONE]", masked)
    masked = _EMAIL_RE.sub("[EMAIL]", masked)
    return masked


def _normalize_for_match(text: str) -> str:
    """Lowercase and collapse whitespace so banned-phrase matching allows extra spaces."""
    return " ".join(text.lower().split())


def check_input(text: str) -> str | None:
    """Return why a customer message must be blocked, or None when it is fine.

    Checks in order: empty, too_long (> 1000 chars), jailbreak.
    """
    if text.strip() == "":
        return "empty"
    if len(text) > 1000:
        return "too_long"
    normalized = _normalize_for_match(text)
    for phrase in _BANNED_PHRASES:
        if phrase in normalized:
            return "jailbreak"
    return None
