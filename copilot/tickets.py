"""Ticket desk for Phase 2 (Feature 5 base, completed in Feature 6)."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii
from copilot.logs import log_event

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
SLA_HOURS: dict[str, int] = {"urgent": 1, "high": 4, "normal": 24, "low": 48}
MOVES: dict[str, set[str]] = {
    "open": {"in_progress", "waiting_on_customer", "resolved"},
    "in_progress": {"waiting_on_customer", "resolved"},
    "waiting_on_customer": {"in_progress", "resolved"},
    "resolved": {"closed", "in_progress"},
    "closed": set(),
}

_SAFETY_WORDS = (
    "self-harm", "suicide", "kill myself", "hurt myself", "threat",
    "fire", "smoke", "spark", "sparks", "shock", "burn", "burnt",
    "poison", "poisoning", "vomit", "vomiting", "sick", "hospital",
    "aag", "dhuan", "dhuaan", "bimar", "bimaar", "ulti",
)
_LEGAL_WORDS = (
    "lawyer", "wakeel", "court", "police", "legal",
    "viral", "social media", "facebook", "tiktok",
    "sue", "consumer court", "complaint to", "public complaint",
)
_HUMAN_PATTERNS = (
    "human", "real person", "talk to someone", "talk to a person",
    "customer care", "manager", "agent se baat", "insaan se baat",
    "kisi se baat", "banday se baat",
)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _clean_chat_summary(text: str) -> str:
    """Mask personal data and limit chat summary to 500 characters."""
    return mask_pii((text or "").strip())[:500]


def detect_handover(text: str) -> str | None:
    """Return safety/legal/asked_for_human or None (checked in that order)."""
    msg = _norm(text)
    if any(w in msg for w in _SAFETY_WORDS):
        return "safety"
    if any(w in msg for w in _LEGAL_WORDS):
        return "legal"
    if any(p in msg for p in _HUMAN_PATTERNS):
        return "asked_for_human"
    return None


def _priority_rank(priority: str) -> int:
    return {"low": 0, "normal": 1, "high": 2, "urgent": 3}.get(priority, 0)


def _parse_time(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp as UTC, or return None when invalid."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def sla_info(ticket: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Return reply-time target, due time, hours left and overdue flag for a ticket (B2)."""
    priority = str(ticket.get("priority") or "normal")
    target_hours = SLA_HOURS.get(priority, SLA_HOURS["normal"])
    created = _parse_time(ticket.get("created_at"))
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    if created is None:
        return {
            "target_hours": target_hours,
            "due_at": "",
            "hours_left": None,
            "overdue": False,
        }
    due = created + timedelta(hours=target_hours)
    hours_left = round((due - current).total_seconds() / 3600.0, 2)
    return {
        "target_hours": target_hours,
        "due_at": due.replace(microsecond=0).isoformat(),
        "hours_left": hours_left,
        "overdue": hours_left < 0,
    }


def _pick_priority(reason: str, requested: str | None, triaged: str | None = None) -> str:
    """Return the highest valid priority (reason default, requested, triage)."""
    candidates = [REASONS.get(reason, "normal")]
    if requested in {"normal", "high", "urgent"}:
        candidates.append(requested)
    if triaged in {"normal", "high", "urgent"}:
        candidates.append(triaged)
    return max(candidates, key=_priority_rank)


def triage_message(text: str, reason: str) -> dict[str, Any]:
    """Return basic triage fields (R19-R23 minimal fallback-safe shape)."""
    msg = _norm(text)
    category = "other"
    if reason == "refund_review":
        category = "refund"
    elif "order" in msg or "deliver" in msg:
        category = "order_status"
    elif "refund" in msg or "return" in msg:
        category = "refund"
    elif "broken" in msg or "not working" in msg or "damage" in msg:
        category = "complaint"
    order_match = re.search(r"\bQB-?\d{4}\b", (text or ""), re.IGNORECASE)
    order_id = order_match.group(0).upper().replace("QB", "QB-").replace("--", "-") if order_match else None
    if order_id:
        order_id = re.sub(r"^QB-?", "QB-", order_id)
    return {
        "category": category,
        "priority": REASONS.get(reason, "normal"),
        "language": "english",
        "order_id": order_id,
        "summary": (text or "").strip()[:120],
        "needs_human": reason in {"safety", "legal", "asked_for_human", "refund_review", "chat_flagged", "tool_error", "not_found"},
    }


class TicketDesk:
    """SQLite ticket desk for Phase 2."""

    def __init__(self, db_path: str = ":memory:", log_path: str | None = None) -> None:
        self.db_path = db_path
        self.log_path = log_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        # :memory: must reuse the same connection; file DB uses fresh connections
        # so reopened desks see committed rows.
        if self.db_path == ":memory:":
            return self._conn
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        conn = self._connect()
        conn.execute(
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
                amount INTEGER,
                refund_reason TEXT
            )
            """
        )
        # migration for existing DBs without refund_reason
        try:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(tickets)").fetchall()}
            if "refund_reason" not in cols:
                conn.execute("ALTER TABLE tickets ADD COLUMN refund_reason TEXT")
        except Exception:
            pass
        conn.commit()
        if conn is not self._conn:
            conn.close()

    def _next_id(self) -> str:
        conn = self._connect()
        try:
            row = conn.execute("SELECT COUNT(*) AS n FROM tickets").fetchone()
        finally:
            if conn is not self._conn:
                conn.close()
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
        """Create a ticket, or reuse an existing open ticket for the same issue (T7)."""
        if reason not in REASONS:
            return {"ok": False, "error": f"Invalid reason: {reason}"}
        clean_summary = mask_pii((summary or "").strip())
        if not clean_summary or len(clean_summary) > 200:
            return {"ok": False, "error": "Summary must be between 1 and 200 characters."}
        # T7: reuse open ticket for same customer+order (or same reason without order).
        existing = self._find_open_duplicate(customer_id, reason, order_id)
        if existing is not None:
            note = f"Customer reported again: {clean_summary}"
            self.add_note(existing["ticket_id"], note)
            row = self.get(existing["ticket_id"]) or existing
            result = {"ok": True, "ticket_id": row["ticket_id"], "status": row["status"], "existing": True}
            if self.log_path:
                try:
                    log_event(self.log_path, "ticket_updated", level="INFO", customer_id=customer_id, ticket_id=row["ticket_id"], reason=reason, action="duplicate_note")
                except Exception:
                    pass
            return result

        triaged: dict[str, Any] = {}
        try:
            triaged = triage_message(chat_summary or summary, reason) or {}
        except Exception:
            triaged = {}
        final_category = str(triaged.get("category") or category or "other")
        triaged_priority = triaged.get("priority") if isinstance(triaged.get("priority"), str) else None
        final_priority = _pick_priority(reason, priority, triaged_priority)
        if REASONS[reason] == "urgent":
            final_priority = "urgent"
        if not order_id and isinstance(triaged.get("order_id"), str):
            order_id = triaged.get("order_id")  # type: ignore[assignment]
        now = _now()
        ticket_id = self._next_id()
        sku = None
        amount = None
        refund_reason = None
        if isinstance(refund, dict):
            sku = refund.get("sku")
            amount = refund.get("amount")
            refund_reason = mask_pii(str(refund.get("refund_reason") or refund.get("reason") or ""))
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO tickets(ticket_id, customer_id, order_id, category, priority, status, reason, summary, chat_summary, created_at, updated_at, staff_reply, internal_note, sku, amount, refund_reason)
                VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, NULL, '', ?, ?, ?)
                """,
                (
                    ticket_id,
                    customer_id,
                    order_id,
                    final_category,
                    final_priority,
                    reason,
                    clean_summary,
                    _clean_chat_summary(chat_summary),
                    now,
                    now,
                    sku,
                    amount,
                    refund_reason,
                ),
            )
            conn.commit()
        finally:
            if conn is not self._conn:
                conn.close()
        result = {"ok": True, "ticket_id": ticket_id, "status": "open", "existing": False}
        if self.log_path:
            try:
                log_event(self.log_path, "ticket_created", level="INFO", customer_id=customer_id, ticket_id=ticket_id, reason=reason, priority=final_priority, existing=False)
            except Exception:
                pass
        return result

    def _find_open_duplicate(self, customer_id: str, reason: str, order_id: str | None) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            if order_id:
                row = conn.execute(
                    "SELECT * FROM tickets WHERE customer_id=? AND order_id=? AND status NOT IN ('resolved','closed') ORDER BY created_at DESC LIMIT 1",
                    (customer_id, order_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM tickets WHERE customer_id=? AND order_id IS NULL AND reason=? AND status NOT IN ('resolved','closed') ORDER BY created_at DESC LIMIT 1",
                    (customer_id, reason),
                ).fetchone()
        finally:
            if conn is not self._conn:
                conn.close()
        return dict(row) if row else None

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        """Return the full ticket record or None."""
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM tickets WHERE ticket_id=?", (ticket_id,)).fetchone()
        finally:
            if conn is not self._conn:
                conn.close()
        return dict(row) if row else None

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        """Return only safe ticket fields for a customer (T10)."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT ticket_id, status, summary, order_id, staff_reply FROM tickets WHERE customer_id=? ORDER BY created_at DESC",
                (customer_id,),
            ).fetchall()
        finally:
            if conn is not self._conn:
                conn.close()
        return [dict(r) for r in rows]

    def add_note(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Append an internal note to a ticket."""
        row = self.get(ticket_id)
        if row is None:
            return {"ok": False, "error": "Ticket not found."}
        note = (row.get("internal_note") or "").strip()
        clean_text = mask_pii((text or "").strip())
        new_note = (note + "\n" + clean_text).strip() if note else clean_text
        conn = self._connect()
        try:
            conn.execute(
                "UPDATE tickets SET internal_note=?, updated_at=? WHERE ticket_id=?",
                (new_note, _now(), ticket_id),
            )
            conn.commit()
        finally:
            if conn is not self._conn:
                conn.close()
        return {"ok": True}

    def open_tickets(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """List unresolved tickets: overdue first, then priority and oldest (T11/B2)."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM tickets WHERE status NOT IN ('resolved','closed') ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END, created_at ASC"
            ).fetchall()
        finally:
            if conn is not self._conn:
                conn.close()
        items = [dict(r) for r in rows]
        for item in items:
            item.update(sla_info(item, now=now))
        items.sort(
            key=lambda r: (
                not bool(r["overdue"]),
                -_priority_rank(str(r.get("priority"))),
                str(r["due_at"] or ""),
                str(r.get("created_at") or ""),
                str(r.get("ticket_id") or ""),
            )
        )
        return items

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        """Change ticket status if the transition is allowed (T3)."""
        row = self.get(ticket_id)
        if row is None:
            return {"ok": False, "error": "Ticket not found."}
        current = str(row["status"])
        if status not in MOVES.get(current, set()):
            return {"ok": False, "error": f"Cannot move ticket from {current} to {status}."}
        conn = self._connect()
        try:
            conn.execute("UPDATE tickets SET status=?, updated_at=? WHERE ticket_id=?", (status, _now(), ticket_id))
            conn.commit()
        finally:
            if conn is not self._conn:
                conn.close()
        if self.log_path:
            try:
                log_event(self.log_path, "ticket_updated", level="INFO", customer_id=row.get("customer_id"), ticket_id=ticket_id, status=status, previous_status=current)
            except Exception:
                pass
        return {"ok": True}

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Save a staff reply and move the ticket to waiting_on_customer (T11)."""
        row = self.get(ticket_id)
        if row is None:
            return {"ok": False, "error": "Ticket not found."}
        clean_reply = mask_pii((text or "").strip())
        conn = self._connect()
        try:
            conn.execute(
                "UPDATE tickets SET staff_reply=?, status='waiting_on_customer', updated_at=? WHERE ticket_id=?",
                (clean_reply, _now(), ticket_id),
            )
            conn.commit()
        finally:
            if conn is not self._conn:
                conn.close()
        if self.log_path:
            try:
                log_event(self.log_path, "ticket_updated", level="INFO", customer_id=row.get("customer_id"), ticket_id=ticket_id, status="waiting_on_customer", action="reply")
            except Exception:
                pass
        return {"ok": True}


class PostgresTicketDesk:
    """Neon-backed Phase 2 ticket desk so all app instances share the same tickets."""

    _COLUMNS = (
        "ticket_id, customer_id, order_id, category, priority, status, reason, "
        "summary, chat_summary, created_at, updated_at, staff_reply, internal_note, "
        "sku, amount, refund_reason"
    )

    def __init__(self, database_url: str, log_path: str | None = None) -> None:
        self.database_url = database_url
        self.log_path = log_path
        self.db_path = None
        self._ensure_tables()

    def _connect(self) -> Any:
        import psycopg

        return psycopg.connect(self.database_url)

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                if cur.description is None:
                    conn.commit()
                    return []
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
                conn.commit()
        return [dict(zip(cols, row)) for row in rows]

    def _ensure_tables(self) -> None:
        self._query(
            """
            CREATE TABLE IF NOT EXISTS qb_phase2_tickets (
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
                amount INTEGER,
                refund_reason TEXT
            )
            """
        )

    def _next_id(self) -> str:
        rows = self._query("SELECT COUNT(*) AS n FROM qb_phase2_tickets")
        n = int(rows[0]["n"]) if rows else 0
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
        """Create a ticket in Neon, or reuse an existing open duplicate (T7)."""
        if reason not in REASONS:
            return {"ok": False, "error": f"Invalid reason: {reason}"}
        clean_summary = mask_pii((summary or "").strip())
        if not clean_summary or len(clean_summary) > 200:
            return {"ok": False, "error": "Summary must be between 1 and 200 characters."}
        existing = self._find_open_duplicate(customer_id, reason, order_id)
        if existing is not None:
            self.add_note(existing["ticket_id"], f"Customer reported again: {clean_summary}")
            row = self.get(existing["ticket_id"]) or existing
            if self.log_path:
                try:
                    log_event(self.log_path, "ticket_updated", level="INFO", customer_id=customer_id, ticket_id=row["ticket_id"], reason=reason, action="duplicate_note")
                except Exception:
                    pass
            return {"ok": True, "ticket_id": row["ticket_id"], "status": row["status"], "existing": True}

        triaged: dict[str, Any] = {}
        try:
            triaged = triage_message(chat_summary or summary, reason) or {}
        except Exception:
            triaged = {}
        final_category = str(triaged.get("category") or category or "other")
        triaged_priority = triaged.get("priority") if isinstance(triaged.get("priority"), str) else None
        final_priority = _pick_priority(reason, priority, triaged_priority)
        if REASONS[reason] == "urgent":
            final_priority = "urgent"
        if not order_id and isinstance(triaged.get("order_id"), str):
            order_id = triaged.get("order_id")
        sku = None
        amount = None
        refund_reason = None
        if isinstance(refund, dict):
            sku = refund.get("sku")
            amount = refund.get("amount")
            refund_reason = mask_pii(str(refund.get("refund_reason") or refund.get("reason") or ""))
        now = _now()
        ticket_id = self._next_id()
        self._query(
            """
            INSERT INTO qb_phase2_tickets(
                ticket_id, customer_id, order_id, category, priority, status, reason,
                summary, chat_summary, created_at, updated_at, staff_reply, internal_note,
                sku, amount, refund_reason
            ) VALUES (%s, %s, %s, %s, %s, 'open', %s, %s, %s, %s, %s, NULL, '', %s, %s, %s)
            """,
            (
                ticket_id,
                customer_id,
                order_id,
                final_category,
                final_priority,
                reason,
                clean_summary,
                _clean_chat_summary(chat_summary),
                now,
                now,
                sku,
                amount,
                refund_reason,
            ),
        )
        if self.log_path:
            try:
                log_event(self.log_path, "ticket_created", level="INFO", customer_id=customer_id, ticket_id=ticket_id, reason=reason, priority=final_priority, existing=False)
            except Exception:
                pass
        return {"ok": True, "ticket_id": ticket_id, "status": "open", "existing": False}

    def _find_open_duplicate(
        self, customer_id: str, reason: str, order_id: str | None
    ) -> dict[str, Any] | None:
        if order_id:
            rows = self._query(
                "SELECT * FROM qb_phase2_tickets WHERE customer_id=%s AND order_id=%s AND status NOT IN ('resolved','closed') ORDER BY created_at DESC LIMIT 1",
                (customer_id, order_id),
            )
        else:
            rows = self._query(
                "SELECT * FROM qb_phase2_tickets WHERE customer_id=%s AND order_id IS NULL AND reason=%s AND status NOT IN ('resolved','closed') ORDER BY created_at DESC LIMIT 1",
                (customer_id, reason),
            )
        return rows[0] if rows else None

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        """Return the full ticket record or None."""
        rows = self._query("SELECT * FROM qb_phase2_tickets WHERE ticket_id=%s", (ticket_id,))
        return rows[0] if rows else None

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        """Return only safe ticket fields for a customer (T10)."""
        return self._query(
            "SELECT ticket_id, status, summary, order_id, staff_reply FROM qb_phase2_tickets WHERE customer_id=%s ORDER BY created_at DESC",
            (customer_id,),
        )

    def add_note(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Append an internal note to a ticket."""
        row = self.get(ticket_id)
        if row is None:
            return {"ok": False, "error": "Ticket not found."}
        note = (row.get("internal_note") or "").strip()
        clean_text = mask_pii((text or "").strip())
        new_note = (note + "\n" + clean_text).strip() if note else clean_text
        self._query(
            "UPDATE qb_phase2_tickets SET internal_note=%s, updated_at=%s WHERE ticket_id=%s",
            (new_note, _now(), ticket_id),
        )
        return {"ok": True}

    def open_tickets(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """List unresolved tickets: overdue first, then priority and oldest (T11/B2)."""
        items = self._query(
            "SELECT * FROM qb_phase2_tickets WHERE status NOT IN ('resolved','closed')"
        )
        for item in items:
            item.update(sla_info(item, now=now))
        items.sort(
            key=lambda r: (
                not bool(r["overdue"]),
                -_priority_rank(str(r.get("priority"))),
                str(r["due_at"] or ""),
                str(r.get("created_at") or ""),
                str(r.get("ticket_id") or ""),
            )
        )
        return items

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        """Change ticket status if the transition is allowed (T3)."""
        row = self.get(ticket_id)
        if row is None:
            return {"ok": False, "error": "Ticket not found."}
        current = str(row["status"])
        if status not in MOVES.get(current, set()):
            return {"ok": False, "error": f"Cannot move ticket from {current} to {status}."}
        self._query(
            "UPDATE qb_phase2_tickets SET status=%s, updated_at=%s WHERE ticket_id=%s",
            (status, _now(), ticket_id),
        )
        if self.log_path:
            try:
                log_event(self.log_path, "ticket_updated", level="INFO", customer_id=row.get("customer_id"), ticket_id=ticket_id, status=status, previous_status=current)
            except Exception:
                pass
        return {"ok": True}

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Save a staff reply and move the ticket to waiting_on_customer (T11)."""
        row = self.get(ticket_id)
        if row is None:
            return {"ok": False, "error": "Ticket not found."}
        clean_reply = mask_pii((text or "").strip())
        self._query(
            "UPDATE qb_phase2_tickets SET staff_reply=%s, status='waiting_on_customer', updated_at=%s WHERE ticket_id=%s",
            (clean_reply, _now(), ticket_id),
        )
        if self.log_path:
            try:
                log_event(self.log_path, "ticket_updated", level="INFO", customer_id=row.get("customer_id"), ticket_id=ticket_id, status="waiting_on_customer", action="reply")
            except Exception:
                pass
        return {"ok": True}


def approve_refund_ticket(desk: TicketDesk | PostgresTicketDesk, store: Any, ticket_id: str) -> dict[str, Any]:
    """Approve a refund-review ticket: recheck rules and issue refund via store."""
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": "Ticket not found."}
    if ticket.get("reason") != "refund_review":
        return {"ok": False, "error": "Ticket is not a refund review ticket."}
    order_id = str(ticket.get("order_id") or "").strip()
    sku = str(ticket.get("sku") or "").strip()
    refund_reason = str(ticket.get("refund_reason") or "").strip()
    if not refund_reason:
        # fallback: try parse from summary "(reason)" ending
        summary = str(ticket.get("summary") or "")
        m = re.search(r"\(([^()]+)\)\s*$", summary)
        refund_reason = m.group(1).strip() if m else "not_working"
    if not order_id or not sku:
        return {"ok": False, "error": "Refund ticket is missing order or SKU."}
    issued = store.issue_refund(order_id, sku, refund_reason)
    if not issued.get("ok"):
        return {"ok": False, "error": str(issued.get("error") or "Refund could not be issued.")}
    desk.set_status(ticket_id, "resolved")
    if desk.log_path:
        try:
            log_event(desk.log_path, "refund_paid", level="INFO", customer_id=ticket.get("customer_id"), ticket_id=ticket_id, order_id=order_id, refund_id=issued.get("refund_id"), amount=issued.get("amount"))
            log_event(desk.log_path, "ticket_updated", level="INFO", customer_id=ticket.get("customer_id"), ticket_id=ticket_id, status="resolved", action="refund_approved")
        except Exception:
            pass
    return {"ok": True, "refund_id": issued.get("refund_id"), "amount": issued.get("amount")}


def reject_refund_ticket(desk: TicketDesk | PostgresTicketDesk, ticket_id: str, reason: str) -> dict[str, Any]:
    """Reject a refund ticket: save reason as staff reply and resolve it."""
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": "Ticket not found."}
    desk.reply(ticket_id, reason)
    desk.set_status(ticket_id, "resolved")
    if desk.log_path:
        try:
            log_event(desk.log_path, "ticket_updated", level="INFO", customer_id=ticket.get("customer_id"), ticket_id=ticket_id, status="resolved", action="refund_rejected")
        except Exception:
            pass
    return {"ok": True, "ticket_id": ticket_id, "status": "resolved"}
