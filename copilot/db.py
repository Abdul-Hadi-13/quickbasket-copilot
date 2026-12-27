"""Persistence layer for QuickBasket API (Neon PostgreSQL or offline in-memory)."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from copilot.safety import mask_pii
from copilot.store import normalize_order_id

_ORDER_ID_RE = re.compile(r"(?<![A-Za-z0-9])#?\s*qb[ -]?(\d{4})(?!\d)", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _extract_order_ids(text: str) -> list[str]:
    found: list[str] = []
    for match in _ORDER_ID_RE.finditer(text):
        norm = normalize_order_id(match.group(0))
        if norm and norm not in found:
            found.append(norm)
    return found


class InMemoryRepository:
    """Thread-safe-enough in-memory repository for offline tests and local dev."""

    def __init__(self) -> None:
        self._conversations: dict[str, dict[str, Any]] = {}
        self._messages: dict[str, list[dict[str, Any]]] = {}
        self._pending_approvals: dict[str, dict[str, Any]] = {}
        self._tickets: dict[str, dict[str, Any]] = {}
        self._refunds: dict[str, dict[str, Any]] = {}
        self._checkpoints: dict[str, Any] | None = None
        self._checkpoints_by_key: dict[str, Any] = {}
        self._customer_sessions: dict[str, dict[str, Any]] = {}
        self._staff_tokens: set[str] = set()
        self._message_times: dict[str, list[float]] = {}
        self._failed_logins: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._chat_attempts: dict[str, dict[str, Any]] = {}

    def add_message(
        self, thread_id: str, role: str, content: str, *, status: str = "active"
    ) -> None:
        masked = mask_pii(content)
        now = _now_iso()
        convo = self._conversations.setdefault(
            thread_id,
            {
                "thread_id": thread_id,
                "status": status,
                "order_ids": [],
                "updated_at": now,
            },
        )
        for oid in _extract_order_ids(masked):
            if oid not in convo["order_ids"]:
                convo["order_ids"].append(oid)
        convo["status"] = status
        convo["updated_at"] = now
        self._messages.setdefault(thread_id, []).append(
            {"role": role, "content": masked, "created_at": now}
        )

    def set_conversation_status(self, thread_id: str, status: str) -> None:
        now = _now_iso()
        convo = self._conversations.setdefault(
            thread_id,
            {
                "thread_id": thread_id,
                "status": status,
                "order_ids": [],
                "updated_at": now,
            },
        )
        convo["status"] = status
        convo["updated_at"] = now

    def list_conversations(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for tid, convo in self._conversations.items():
            msgs = self._messages.get(tid, [])
            rows.append(
                {
                    "thread_id": tid,
                    "status": convo["status"],
                    "order_ids": list(convo["order_ids"]),
                    "message_count": len(msgs),
                    "last_message": msgs[-1]["content"] if msgs else "",
                    "updated_at": convo["updated_at"],
                }
            )
        return sorted(rows, key=lambda r: r["updated_at"], reverse=True)

    def get_conversation(self, thread_id: str) -> dict[str, Any] | None:
        convo = self._conversations.get(thread_id)
        if convo is None:
            return None
        return {
            "thread_id": thread_id,
            "status": convo["status"],
            "order_ids": list(convo["order_ids"]),
            "messages": [dict(m) for m in self._messages.get(thread_id, [])],
            "updated_at": convo["updated_at"],
        }

    def set_pending_approval(self, thread_id: str, approval: dict[str, Any]) -> None:
        self._pending_approvals[thread_id] = dict(approval)
        self.set_conversation_status(thread_id, "approval_required")

    def get_pending_approval(self, thread_id: str) -> dict[str, Any] | None:
        item = self._pending_approvals.get(thread_id)
        return dict(item) if item is not None else None

    def clear_pending_approval(self, thread_id: str) -> None:
        self._pending_approvals.pop(thread_id, None)

    def list_pending_approvals(self) -> list[dict[str, Any]]:
        return [
            {k: v for k, v in item.items() if k != "raw_interrupt"}
            for item in self._pending_approvals.values()
        ]

    def sync_tickets(self, tickets: list[dict[str, Any]]) -> None:
        for t in tickets:
            self._tickets.setdefault(
                t["ticket_id"],
                {**t, "created_at": t.get("created_at", _now_iso())},
            )

    def list_tickets(self) -> list[dict[str, Any]]:
        return list(self._tickets.values())

    def sync_refunds(self, refunds: list[dict[str, Any]]) -> None:
        for r in refunds:
            self._refunds.setdefault(
                r["refund_id"],
                {**r, "created_at": r.get("created_at", _now_iso())},
            )

    def list_refunds(self) -> list[dict[str, Any]]:
        return list(self._refunds.values())

    def list_messages_for_customer(self, customer_id: str, limit: int = 200) -> list[dict[str, Any]]:
        """Return stored Phase 2 chat messages for one customer (newest last)."""
        prefix = f"{customer_id}:"
        rows: list[dict[str, Any]] = []
        for tid, msgs in self._messages.items():
            if not str(tid).startswith(prefix):
                continue
            chat_id = str(tid)[len(prefix):]
            for m in msgs:
                role = str(m.get("role", ""))
                rows.append(
                    {
                        "time": m.get("created_at"),
                        "event": "message_in" if role == "user" else "message_out",
                        "chat_id": chat_id,
                        "text": str(m.get("content", "")),
                        "customer_id": customer_id,
                    }
                )
        rows.sort(key=lambda r: str(r.get("time", "")))
        limit = max(1, min(int(limit), 500))
        return rows[-limit:]

    def save_checkpoints(self, state: dict[str, Any], key: str = "main") -> None:
        """Store the JSON-safe chat checkpoint state for later runs."""
        snapshot = json.loads(json.dumps(state))
        if key == "main":
            self._checkpoints = snapshot
        else:
            self._checkpoints_by_key[key] = snapshot

    def load_checkpoints(self, key: str = "main") -> dict[str, Any] | None:
        """Return a copy of the stored chat checkpoint state, if any."""
        stored = self._checkpoints if key == "main" else self._checkpoints_by_key.get(key)
        if stored is None:
            return None
        return json.loads(json.dumps(stored))

    def create_customer_session(self, token: str, customer_id: str, name: str) -> None:
        """Record a verified customer login token (A8/G16)."""
        self._customer_sessions[token] = {"customer_id": customer_id, "name": name}

    def get_customer_session(self, token: str) -> dict[str, Any] | None:
        """Return the session for a customer token, or None when invalid."""
        session = self._customer_sessions.get(token)
        return dict(session) if session is not None else None

    def delete_customer_session(self, token: str) -> None:
        """Remove a customer session on logout."""
        self._customer_sessions.pop(token, None)

    def create_staff_session(self, token: str) -> None:
        """Record an authenticated staff token."""
        self._staff_tokens.add(token)

    def is_staff_token_valid(self, token: str) -> bool:
        """Return True when a staff token is active."""
        return token in self._staff_tokens

    def delete_staff_session(self, token: str) -> None:
        """Invalidate a staff token on logout."""
        self._staff_tokens.discard(token)

    def count_recent_messages(self, customer_id: str, now: float, window: float) -> int:
        """Return how many chat messages this customer sent within the window (G15)."""
        return len([t for t in self._message_times.get(customer_id, []) if now - t < window])

    def record_message_time(self, customer_id: str, now: float, window: float) -> None:
        """Record one chat message timestamp for G15 rate limiting."""
        recent = [t for t in self._message_times.get(customer_id, []) if now - t < window]
        recent.append(now)
        self._message_times[customer_id] = recent

    def is_login_locked(self, customer_id: str, now: float) -> bool:
        """Return True when this customer ID is locked after failed logins (G16)."""
        return self._locked_until.get(customer_id, 0.0) > now

    def count_recent_failures(self, customer_id: str, now: float, window: float) -> int:
        """Return failed login attempts within the window (G16)."""
        return len([t for t in self._failed_logins.get(customer_id, []) if now - t < window])

    def record_failed_login(
        self, customer_id: str, now: float, window: float, max_failures: int
    ) -> None:
        """Record a failed login and lock the ID once max_failures is reached (G16)."""
        recent = [t for t in self._failed_logins.get(customer_id, []) if now - t < window]
        recent.append(now)
        self._failed_logins[customer_id] = recent
        if len(recent) >= max_failures:
            self._locked_until[customer_id] = now + window

    def clear_failed_logins(self, customer_id: str) -> None:
        """Clear failed login history after a successful login."""
        self._failed_logins.pop(customer_id, None)

    def create_chat_attempt(
        self, attempt_id: str, customer_id: str, now: float, window: float
    ) -> None:
        """Remember a rate-limited SSE attempt so a one-time fallback does not double count."""
        self._chat_attempts = {
            k: v for k, v in self._chat_attempts.items() if float(v["expires_at"]) > now
        }
        self._chat_attempts[attempt_id] = {"customer_id": customer_id, "expires_at": now + window}

    def consume_chat_attempt(self, attempt_id: str, customer_id: str, now: float) -> bool:
        """Consume a valid one-time SSE attempt ID; return False if unknown, reused or expired."""
        item = self._chat_attempts.pop(attempt_id, None)
        if item is None:
            return False
        return item.get("customer_id") == customer_id and float(item["expires_at"]) > now


class NeonRepository:
    """PostgreSQL repository backed by Neon (used when DATABASE_URL is set)."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self._ensure_tables()

    def _connect(self) -> Any:
        import psycopg

        return psycopg.connect(self.database_url)

    def _ensure_tables(self) -> None:
        ddl = """
        CREATE TABLE IF NOT EXISTS qb_conversations (
            thread_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            order_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_messages (
            id BIGSERIAL PRIMARY KEY,
            thread_id TEXT NOT NULL REFERENCES qb_conversations(thread_id) ON DELETE CASCADE,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_pending_approvals (
            thread_id TEXT PRIMARY KEY,
            payload JSONB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_tickets (
            ticket_id TEXT PRIMARY KEY,
            summary TEXT NOT NULL,
            category TEXT NOT NULL,
            priority TEXT NOT NULL,
            order_id TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_refunds (
            refund_id TEXT PRIMARY KEY,
            order_id TEXT NOT NULL,
            sku TEXT NOT NULL,
            reason TEXT NOT NULL,
            amount INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_checkpoints (
            id TEXT PRIMARY KEY,
            payload JSONB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_customer_sessions (
            token TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_staff_sessions (
            token TEXT PRIMARY KEY,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_message_times (
            id BIGSERIAL PRIMARY KEY,
            customer_id TEXT NOT NULL,
            ts DOUBLE PRECISION NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_failed_logins (
            id BIGSERIAL PRIMARY KEY,
            customer_id TEXT NOT NULL,
            ts DOUBLE PRECISION NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_login_locks (
            customer_id TEXT PRIMARY KEY,
            locked_until DOUBLE PRECISION NOT NULL
        );
        CREATE TABLE IF NOT EXISTS qb_chat_attempts (
            attempt_id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            expires_at DOUBLE PRECISION NOT NULL
        );
        """
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(ddl)
            conn.commit()

    def add_message(
        self, thread_id: str, role: str, content: str, *, status: str = "active"
    ) -> None:
        masked = mask_pii(content)
        now = _now_iso()
        new_ids = _extract_order_ids(masked)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT order_ids FROM qb_conversations WHERE thread_id = %s",
                    (thread_id,),
                )
                row = cur.fetchone()
                existing_ids: list[str] = list(row[0]) if row and row[0] else []
                for oid in new_ids:
                    if oid not in existing_ids:
                        existing_ids.append(oid)
                cur.execute(
                    """
                    INSERT INTO qb_conversations (thread_id, status, order_ids, updated_at)
                    VALUES (%s, %s, %s::jsonb, %s)
                    ON CONFLICT (thread_id) DO UPDATE SET
                        status = EXCLUDED.status,
                        order_ids = EXCLUDED.order_ids,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (thread_id, status, json.dumps(existing_ids), now),
                )
                cur.execute(
                    """
                    INSERT INTO qb_messages (thread_id, role, content, created_at)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (thread_id, role, masked, now),
                )
            conn.commit()

    def set_conversation_status(self, thread_id: str, status: str) -> None:
        now = _now_iso()
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO qb_conversations (thread_id, status, order_ids, updated_at)
                    VALUES (%s, %s, '[]'::jsonb, %s)
                    ON CONFLICT (thread_id) DO UPDATE SET
                        status = EXCLUDED.status,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (thread_id, status, now),
                )
            conn.commit()

    def list_conversations(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT c.thread_id, c.status, c.order_ids, c.updated_at,
                           COUNT(m.id) AS msg_count,
                           COALESCE(
                               (SELECT content FROM qb_messages m2
                                WHERE m2.thread_id = c.thread_id
                                ORDER BY m2.id DESC LIMIT 1),
                               ''
                           ) AS last_message
                    FROM qb_conversations c
                    LEFT JOIN qb_messages m ON m.thread_id = c.thread_id
                    GROUP BY c.thread_id, c.status, c.order_ids, c.updated_at
                    ORDER BY c.updated_at DESC
                    """
                )
                rows = cur.fetchall()
        return [
            {
                "thread_id": r[0],
                "status": r[1],
                "order_ids": list(r[2] or []),
                "updated_at": r[3],
                "message_count": int(r[4]),
                "last_message": r[5],
            }
            for r in rows
        ]

    def get_conversation(self, thread_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status, order_ids, updated_at FROM qb_conversations WHERE thread_id = %s",
                    (thread_id,),
                )
                convo = cur.fetchone()
                if convo is None:
                    return None
                cur.execute(
                    "SELECT role, content, created_at FROM qb_messages WHERE thread_id = %s ORDER BY id ASC",
                    (thread_id,),
                )
                msgs = cur.fetchall()
        return {
            "thread_id": thread_id,
            "status": convo[0],
            "order_ids": list(convo[1] or []),
            "updated_at": convo[2],
            "messages": [
                {"role": m[0], "content": m[1], "created_at": m[2]} for m in msgs
            ],
        }

    def set_pending_approval(self, thread_id: str, approval: dict[str, Any]) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO qb_pending_approvals (thread_id, payload)
                    VALUES (%s, %s::jsonb)
                    ON CONFLICT (thread_id) DO UPDATE SET payload = EXCLUDED.payload
                    """,
                    (thread_id, json.dumps(approval)),
                )
            conn.commit()
        self.set_conversation_status(thread_id, "approval_required")

    def get_pending_approval(self, thread_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT payload FROM qb_pending_approvals WHERE thread_id = %s",
                    (thread_id,),
                )
                row = cur.fetchone()
        return dict(row[0]) if row else None

    def clear_pending_approval(self, thread_id: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM qb_pending_approvals WHERE thread_id = %s",
                    (thread_id,),
                )
            conn.commit()

    def list_pending_approvals(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT payload FROM qb_pending_approvals")
                rows = cur.fetchall()
        return [{k: v for k, v in dict(r[0]).items() if k != "raw_interrupt"} for r in rows]

    def sync_tickets(self, tickets: list[dict[str, Any]]) -> None:
        if not tickets:
            return
        with self._connect() as conn:
            with conn.cursor() as cur:
                for t in tickets:
                    cur.execute(
                        """
                        INSERT INTO qb_tickets (ticket_id, summary, category, priority, order_id, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (ticket_id) DO NOTHING
                        """,
                        (
                            t["ticket_id"],
                            t["summary"],
                            t["category"],
                            t["priority"],
                            t.get("order_id"),
                            t.get("created_at", _now_iso()),
                        ),
                    )
            conn.commit()

    def list_tickets(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT ticket_id, summary, category, priority, order_id, created_at FROM qb_tickets ORDER BY ticket_id ASC"
                )
                rows = cur.fetchall()
        return [
            {
                "ticket_id": r[0],
                "summary": r[1],
                "category": r[2],
                "priority": r[3],
                "order_id": r[4],
                "created_at": r[5],
            }
            for r in rows
        ]

    def sync_refunds(self, refunds: list[dict[str, Any]]) -> None:
        if not refunds:
            return
        with self._connect() as conn:
            with conn.cursor() as cur:
                for r in refunds:
                    cur.execute(
                        """
                        INSERT INTO qb_refunds (refund_id, order_id, sku, reason, amount, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (refund_id) DO NOTHING
                        """,
                        (
                            r["refund_id"],
                            r["order_id"],
                            r["sku"],
                            r["reason"],
                            int(r["amount"]),
                            r.get("created_at", _now_iso()),
                        ),
                    )
            conn.commit()

    def list_refunds(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT refund_id, order_id, sku, reason, amount, created_at FROM qb_refunds ORDER BY refund_id ASC"
                )
                rows = cur.fetchall()
        return [
            {
                "refund_id": r[0],
                "order_id": r[1],
                "sku": r[2],
                "reason": r[3],
                "amount": int(r[4]),
                "created_at": r[5],
            }
            for r in rows
        ]

    def list_messages_for_customer(self, customer_id: str, limit: int = 200) -> list[dict[str, Any]]:
        """Return stored Phase 2 chat messages for one customer (newest last)."""
        prefix = f"{customer_id}:"
        limit = max(1, min(int(limit), 500))
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT thread_id, role, content, created_at
                    FROM qb_messages
                    WHERE thread_id LIKE %s
                    ORDER BY id DESC
                    LIMIT %s
                    """,
                    (prefix + "%", limit),
                )
                rows = cur.fetchall()
        items: list[dict[str, Any]] = []
        for tid, role, content, created_at in rows:
            chat_id = str(tid)[len(prefix):] if str(tid).startswith(prefix) else str(tid)
            items.append(
                {
                    "time": created_at,
                    "event": "message_in" if role == "user" else "message_out",
                    "chat_id": chat_id,
                    "text": str(content or ""),
                    "customer_id": customer_id,
                }
            )
        items.reverse()
        return items

    def save_checkpoints(self, state: dict[str, Any], key: str = "main") -> None:
        """Store the JSON-safe chat checkpoint state in Neon."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO qb_checkpoints (id, payload)
                    VALUES (%s, %s::jsonb)
                    ON CONFLICT (id) DO UPDATE SET payload = EXCLUDED.payload
                    """,
                    (key, json.dumps(state)),
                )
            conn.commit()

    def load_checkpoints(self, key: str = "main") -> dict[str, Any] | None:
        """Return the stored chat checkpoint state from Neon, if any."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT payload FROM qb_checkpoints WHERE id = %s", (key,))
                row = cur.fetchone()
        return dict(row[0]) if row and row[0] else None

    def create_customer_session(self, token: str, customer_id: str, name: str) -> None:
        """Persist a verified customer login token (A8/G16)."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO qb_customer_sessions (token, customer_id, name, created_at) VALUES (%s, %s, %s, %s)",
                    (token, customer_id, name, _now_iso()),
                )
            conn.commit()

    def get_customer_session(self, token: str) -> dict[str, Any] | None:
        """Return a customer session from Neon, or None when invalid."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT customer_id, name FROM qb_customer_sessions WHERE token = %s",
                    (token,),
                )
                row = cur.fetchone()
        return {"customer_id": row[0], "name": row[1]} if row else None

    def delete_customer_session(self, token: str) -> None:
        """Remove a customer session on logout."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM qb_customer_sessions WHERE token = %s", (token,))
            conn.commit()

    def create_staff_session(self, token: str) -> None:
        """Persist an authenticated staff token."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO qb_staff_sessions (token, created_at) VALUES (%s, %s)",
                    (token, _now_iso()),
                )
            conn.commit()

    def is_staff_token_valid(self, token: str) -> bool:
        """Return True when a staff token is active in Neon."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM qb_staff_sessions WHERE token = %s", (token,))
                found = cur.fetchone()
        return found is not None

    def delete_staff_session(self, token: str) -> None:
        """Invalidate a staff token on logout."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM qb_staff_sessions WHERE token = %s", (token,))
            conn.commit()

    def count_recent_messages(self, customer_id: str, now: float, window: float) -> int:
        """Count chat messages in the G15 window."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM qb_message_times WHERE customer_id = %s AND ts > %s",
                    (customer_id, now - window),
                )
                row = cur.fetchone()
        return int(row[0]) if row else 0

    def record_message_time(self, customer_id: str, now: float, window: float) -> None:
        """Record one chat message timestamp and prune old rows."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO qb_message_times (customer_id, ts) VALUES (%s, %s)",
                    (customer_id, now),
                )
                cur.execute("DELETE FROM qb_message_times WHERE ts <= %s", (now - window,))
            conn.commit()

    def is_login_locked(self, customer_id: str, now: float) -> bool:
        """Return True when the customer ID is locked after failed logins (G16)."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT locked_until FROM qb_login_locks WHERE customer_id = %s",
                    (customer_id,),
                )
                row = cur.fetchone()
        return bool(row and float(row[0]) > now)

    def count_recent_failures(self, customer_id: str, now: float, window: float) -> int:
        """Count failed logins within the G16 window."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM qb_failed_logins WHERE customer_id = %s AND ts > %s",
                    (customer_id, now - window),
                )
                row = cur.fetchone()
        return int(row[0]) if row else 0

    def record_failed_login(
        self, customer_id: str, now: float, window: float, max_failures: int
    ) -> None:
        """Record a failed login and lock the ID once max_failures is reached (G16)."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO qb_failed_logins (customer_id, ts) VALUES (%s, %s)",
                    (customer_id, now),
                )
                cur.execute("DELETE FROM qb_failed_logins WHERE ts <= %s", (now - window,))
                cur.execute("SELECT COUNT(*) FROM qb_failed_logins WHERE customer_id = %s", (customer_id,))
                count = int(cur.fetchone()[0])
                if count >= max_failures:
                    cur.execute(
                        """
                        INSERT INTO qb_login_locks (customer_id, locked_until)
                        VALUES (%s, %s)
                        ON CONFLICT (customer_id) DO UPDATE SET locked_until = EXCLUDED.locked_until
                        """,
                        (customer_id, now + window),
                    )
            conn.commit()

    def clear_failed_logins(self, customer_id: str) -> None:
        """Clear failed login history and any lock after successful login."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM qb_failed_logins WHERE customer_id = %s", (customer_id,))
                cur.execute("DELETE FROM qb_login_locks WHERE customer_id = %s", (customer_id,))
            conn.commit()

    def create_chat_attempt(
        self, attempt_id: str, customer_id: str, now: float, window: float
    ) -> None:
        """Remember a rate-limited SSE attempt so a one-time fallback does not double count."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO qb_chat_attempts (attempt_id, customer_id, expires_at) VALUES (%s, %s, %s) ON CONFLICT (attempt_id) DO UPDATE SET customer_id = EXCLUDED.customer_id, expires_at = EXCLUDED.expires_at",
                    (attempt_id, customer_id, now + window),
                )
                cur.execute("DELETE FROM qb_chat_attempts WHERE expires_at <= %s", (now,))
            conn.commit()

    def consume_chat_attempt(self, attempt_id: str, customer_id: str, now: float) -> bool:
        """Consume a valid one-time SSE attempt ID; return False if unknown, reused or expired."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM qb_chat_attempts WHERE attempt_id = %s AND customer_id = %s AND expires_at > %s",
                    (attempt_id, customer_id, now),
                )
                deleted = cur.rowcount
            conn.commit()
        return deleted > 0


class SqliteRepository(InMemoryRepository):
    """SQLite-backed repository for local single-host persistence (stdlib sqlite3 only)."""

    _STATE_KEYS = (
        "conversations",
        "messages",
        "pending_approvals",
        "tickets",
        "refunds",
        "checkpoints",
        "checkpoints_by_key",
        "customer_sessions",
        "staff_tokens",
        "message_times",
        "failed_logins",
        "locked_until",
        "chat_attempts",
    )

    def __init__(self, db_path: str) -> None:
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        super().__init__()
        self._reload()

    def _connect(self) -> Any:
        import sqlite3

        return sqlite3.connect(self.db_path, check_same_thread=False)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS qb_state (key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            conn.commit()

    def _reload(self) -> None:
        """Refresh in-memory maps from SQLite so reopened instances see fresh rows."""
        with self._connect() as conn:
            rows = dict(conn.execute("SELECT key, payload FROM qb_state").fetchall())
        self._conversations = json.loads(rows.get("conversations", "{}"))
        self._messages = json.loads(rows.get("messages", "{}"))
        self._pending_approvals = json.loads(rows.get("pending_approvals", "{}"))
        self._tickets = json.loads(rows.get("tickets", "{}"))
        self._refunds = json.loads(rows.get("refunds", "{}"))
        self._checkpoints = json.loads(rows["checkpoints"]) if "checkpoints" in rows else None
        self._checkpoints_by_key = json.loads(rows.get("checkpoints_by_key", "{}"))
        self._customer_sessions = json.loads(rows.get("customer_sessions", "{}"))
        self._staff_tokens = set(json.loads(rows.get("staff_tokens", "[]")))
        self._message_times = json.loads(rows.get("message_times", "{}"))
        self._failed_logins = json.loads(rows.get("failed_logins", "{}"))
        self._locked_until = json.loads(rows.get("locked_until", "{}"))
        self._chat_attempts = json.loads(rows.get("chat_attempts", "{}"))

    def _flush(self) -> None:
        """Persist the current repository state into SQLite."""
        payloads: dict[str, Any] = {
            "conversations": self._conversations,
            "messages": self._messages,
            "pending_approvals": self._pending_approvals,
            "tickets": self._tickets,
            "refunds": self._refunds,
            "checkpoints_by_key": self._checkpoints_by_key,
            "customer_sessions": self._customer_sessions,
            "staff_tokens": sorted(self._staff_tokens),
            "message_times": self._message_times,
            "failed_logins": self._failed_logins,
            "locked_until": self._locked_until,
            "chat_attempts": self._chat_attempts,
        }
        if self._checkpoints is not None:
            payloads["checkpoints"] = self._checkpoints
        with self._connect() as conn:
            for key, value in payloads.items():
                conn.execute(
                    "INSERT OR REPLACE INTO qb_state (key, payload) VALUES (?, ?)",
                    (key, json.dumps(value)),
                )
            conn.commit()

    def _write_through(self, name: str, *args: Any, **kwargs: Any) -> Any:
        """Reload state, run an InMemoryRepository method, then persist the result."""
        self._reload()
        result = getattr(super(), name)(*args, **kwargs)
        self._flush()
        return result

    def add_message(self, thread_id: str, role: str, content: str, *, status: str = "active") -> None:
        self._write_through("add_message", thread_id, role, content, status=status)

    def set_conversation_status(self, thread_id: str, status: str) -> None:
        self._write_through("set_conversation_status", thread_id, status)

    def set_pending_approval(self, thread_id: str, approval: dict[str, Any]) -> None:
        self._write_through("set_pending_approval", thread_id, approval)

    def clear_pending_approval(self, thread_id: str) -> None:
        self._write_through("clear_pending_approval", thread_id)

    def sync_tickets(self, tickets: list[dict[str, Any]]) -> None:
        self._write_through("sync_tickets", tickets)

    def sync_refunds(self, refunds: list[dict[str, Any]]) -> None:
        self._write_through("sync_refunds", refunds)

    def list_messages_for_customer(self, customer_id: str, limit: int = 200) -> list[dict[str, Any]]:
        self._reload()
        return super().list_messages_for_customer(customer_id, limit)

    def save_checkpoints(self, state: dict[str, Any], key: str = "main") -> None:
        self._write_through("save_checkpoints", state, key)

    def create_customer_session(self, token: str, customer_id: str, name: str) -> None:
        self._write_through("create_customer_session", token, customer_id, name)

    def delete_customer_session(self, token: str) -> None:
        self._write_through("delete_customer_session", token)

    def create_staff_session(self, token: str) -> None:
        self._write_through("create_staff_session", token)

    def delete_staff_session(self, token: str) -> None:
        self._write_through("delete_staff_session", token)

    def record_message_time(self, customer_id: str, now: float, window: float) -> None:
        self._write_through("record_message_time", customer_id, now, window)

    def record_failed_login(
        self, customer_id: str, now: float, window: float, max_failures: int
    ) -> None:
        self._write_through("record_failed_login", customer_id, now, window, max_failures)

    def clear_failed_logins(self, customer_id: str) -> None:
        self._write_through("clear_failed_logins", customer_id)

    def create_chat_attempt(
        self, attempt_id: str, customer_id: str, now: float, window: float
    ) -> None:
        self._write_through("create_chat_attempt", attempt_id, customer_id, now, window)

    def consume_chat_attempt(self, attempt_id: str, customer_id: str, now: float) -> bool:
        self._reload()
        result = super().consume_chat_attempt(attempt_id, customer_id, now)
        self._flush()
        return result

    def get_customer_session(self, token: str) -> dict[str, Any] | None:
        self._reload()
        return super().get_customer_session(token)

    def is_staff_token_valid(self, token: str) -> bool:
        self._reload()
        return super().is_staff_token_valid(token)

    def count_recent_messages(self, customer_id: str, now: float, window: float) -> int:
        self._reload()
        return super().count_recent_messages(customer_id, now, window)

    def is_login_locked(self, customer_id: str, now: float) -> bool:
        self._reload()
        return super().is_login_locked(customer_id, now)

    def count_recent_failures(self, customer_id: str, now: float, window: float) -> int:
        self._reload()
        return super().count_recent_failures(customer_id, now, window)

    def load_checkpoints(self, key: str = "main") -> dict[str, Any] | None:
        self._reload()
        return super().load_checkpoints(key)

    def list_conversations(self) -> list[dict[str, Any]]:
        self._reload()
        return super().list_conversations()

    def get_conversation(self, thread_id: str) -> dict[str, Any] | None:
        self._reload()
        return super().get_conversation(thread_id)

    def get_pending_approval(self, thread_id: str) -> dict[str, Any] | None:
        self._reload()
        return super().get_pending_approval(thread_id)

    def list_pending_approvals(self) -> list[dict[str, Any]]:
        self._reload()
        return super().list_pending_approvals()

    def list_tickets(self) -> list[dict[str, Any]]:
        self._reload()
        return super().list_tickets()

    def list_refunds(self) -> list[dict[str, Any]]:
        self._reload()
        return super().list_refunds()

    def list_messages_for_customer(self, customer_id: str, limit: int = 200) -> list[dict[str, Any]]:
        self._reload()
        return super().list_messages_for_customer(customer_id, limit)


def get_repository(db_path: str | None = None) -> InMemoryRepository | NeonRepository:
    """Return NeonRepository for DATABASE_URL, SqliteRepository for DB_PATH, else memory."""
    load_dotenv()
    if db_path:
        return SqliteRepository(db_path)
    db_url = os.getenv("DATABASE_URL", "").strip()
    if db_url:
        return NeonRepository(db_url)
    local_path = os.getenv("DB_PATH", "").strip()
    if local_path:
        return SqliteRepository(local_path)
    return InMemoryRepository()
