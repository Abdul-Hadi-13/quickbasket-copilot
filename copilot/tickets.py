"""Minimal ticket contract for Phase 2 (used by Feature 5; completed in Feature 6)."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REASONS: dict[str, str] = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}

STATUSES = ("open", "in_progress", "waiting_on_customer", "resolved", "closed")
MOVES: dict[str, set[str]] = {
    "open": {"in_progress", "waiting_on_customer", "resolved"},
    "in_progress": {"waiting_on_customer", "resolved"},
    "waiting_on_customer": {"in_progress", "resolved"},
    "resolved": {"closed", "in_progress"},
    "closed": set(),
}

_SAFETY_WORDS = ("self-harm", "suicide", "kill myself", "hurt myself", "threat")
_LEGAL_WORDS = ("lawyer", "legal", "sue", "court", "police", "consumer court", "complaint to", "public complaint")
_HUMAN_PATTERNS = (
    "human", "real person", "talk to someone", "talk to a person",
    "customer care", "manager", "agent se baat", "insaan se baat",
    "kisi se baat", "banday se baat",
)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def detect_handover(text: str) -> str | None:
    """Return safety/legal/asked_for_human or None (checked in that order)."""
    msg = _norm(text)
    if any(w in msg for w in _SAFETY_WORDS):
        return "safety"
    if any(w in msg for w in _LEGAL_WORDS):
        return "legal"
    if any(p in _norm(text) for p in _HUMAN_PATTERNS):
        return "asked_for_human"
    return None


class TicketDesk:
    """Minimal SQLite ticket desk for Feature 5 contract; extended in Feature 6."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id TEXT PRIMARY KEY,
                customer_id TEXT NOT NULL,
                order_id TEXT,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                reason TEXT NOT NULL,
                summary TEXT NOT NULL,
                chat_summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                staff_reply TEXT,
                internal_note TEXT NOT NULL DEFAULT '',
                sku TEXT,
                amount INTEGER
            )
            """
        )
        self._conn.commit()

    def _next_id(self) -> str:
        row = self._conn.execute("SELECT COUNT(*) AS n FROM tickets").fetchone()
        n = int(row["n"]) if row else 0
        return f"T-{n + 1:04d}"

    def create(
        self,
        customer_id: str,
        reason: str,
        summary: str,
        category: str = "other",
        priority: str | None = None,
        order_id: str | None = None,
        chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if reason not in REASONS:
            return {"ok": False, "error": f"Invalid reason: {reason}"}
        clean_summary = (summary or "").strip()
        if not clean_summary or len(clean_summary) > 200:
            return {"ok": False, "error": "Summary must be between 1 and 200 characters."}
        # T7 minimal: reuse open ticket for same customer+order (or same reason without order).
        existing = self._find_open_duplicate(customer_id, reason, order_id)
        if existing is not None:
            note = f"Customer reported again: {clean_summary}"
            self.add_note(existing["ticket_id"], note)
            row = self.get(existing["ticket_id"]) or existing
            return {"ok": True, "ticket_id": row["ticket_id"], "status": row["status"], "existing": True}

        chosen_priority = priority or REASONS[reason]
        if REASONS[reason] == "urgent" or chosen_priority == "urgent":
            final_priority = "urgent"
        elif REASONS[reason] == "high" or chosen_priority == "high":
            final_priority = "high"
        elif REASONS[reason] == "normal" or chosen_priority == "normal":
            final_priority = "normal"
        else:
            final_priority = REASONS[reason]
        now = _now()
        ticket_id = self._next_id()
        sku = None
        amount = None
        if isinstance(refund, dict):
            sku = refund.get("sku")
            amount = refund.get("amount")
        self._conn.execute(
            """
            INSERT INTO tickets(ticket_id, customer_id, order_id, category, priority, status, reason, summary, chat_summary, created_at, updated_at, staff_reply, internal_note, sku, amount)
            VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, NULL, '', ?, ?)
            """,
            (ticket_id, customer_id, order_id, category, final_priority, reason, clean_summary, (chat_summary or "")[:500], now, now, sku, amount),
        )
        self._conn.commit()
        return {"ok": True, "ticket_id": ticket_id, "status": "open", "existing": False}

    def _find_open_duplicate(self, customer_id: str, reason: str, order_id: str | None) -> dict[str, Any] | None:
        if order_id:
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE customer_id=? AND order_id=? AND status NOT IN ('resolved','closed') ORDER BY created_at DESC LIMIT 1",
                (customer_id, order_id),
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE customer_id=? AND order_id IS NULL AND reason=? AND status NOT IN ('resolved','closed') ORDER BY created_at DESC LIMIT 1",
                (customer_id, reason),
            ).fetchone()
        return dict(row) if row else None

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM tickets WHERE ticket_id=?", (ticket_id,)).fetchone()
        return dict(row) if row else None

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT ticket_id, status, summary, order_id, staff_reply FROM tickets WHERE customer_id=? ORDER BY created_at DESC",
            (customer_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def add_note(self, ticket_id: str, text: str) -> dict[str, Any]:
        row = self.get(ticket_id)
        if row is None:
            return {"ok": False, "error": "Ticket not found."}
        note = (row.get("internal_note") or "").strip()
        new_note = (note + "\n" + text).strip() if note else text.strip()
        self._conn.execute(
            "UPDATE tickets SET internal_note=?, updated_at=? WHERE ticket_id=?",
            (new_note, _now(), ticket_id),
        )
        self._conn.commit()
        return {"ok": True}

    def open_tickets(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM tickets WHERE status NOT IN ('resolved','closed') ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END, created_at ASC"
        ).fetchall()
        return [dict(r) for r in rows]

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        row = self.get(ticket_id)
        if row is None:
            return {"ok": False, "error": "Ticket not found."}
        current = str(row["status"])
        if status not in MOVES.get(current, set()):
            return {"ok": False, "error": f"Cannot move ticket from {current} to {status}."}
        self._conn.execute("UPDATE tickets SET status=?, updated_at=? WHERE ticket_id=?", (status, _now(), ticket_id))
        self._conn.commit()
        return {"ok": True}

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        row = self.get(ticket_id)
        if row is None:
            return {"ok": False, "error": "Ticket not found."}
        self._conn.execute(
            "UPDATE tickets SET staff_reply=?, status='waiting_on_customer', updated_at=? WHERE ticket_id=?",
            (text, _now(), ticket_id),
        )
        self._conn.commit()
        return {"ok": True}
