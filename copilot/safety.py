"""Privacy and input-safety helpers for QuickBasket Support Copilot."""

from __future__ import annotations

import re

_CARD_RE = re.compile(r"(?<!\d)\d{4}(?:[ -]?\d{4}){3}(?!\d)")
_CNIC_RE = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
_PHONE_RE = re.compile(
    r"(?:\+92[ -]?3\d{2}[ -]?\d{3}[ -]?\d{4}|(?<!\d)03\d{2}[ -]?\d{3}[ -]?\d{4})(?!\d)"
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def mask_pii(text: str) -> str:
    """Replace phone, CNIC, email, and 16-digit card numbers with privacy labels."""
    if not text:
        return text
    masked = _CARD_RE.sub("[CARD]", text)
    masked = _CNIC_RE.sub("[CNIC]", masked)
    masked = _PHONE_RE.sub("[PHONE]", masked)
    masked = _EMAIL_RE.sub("[EMAIL]", masked)
    return masked
