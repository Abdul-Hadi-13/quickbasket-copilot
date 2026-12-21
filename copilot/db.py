"""Persistence layer for QuickBasket API (Neon PostgreSQL or offline in-memory)."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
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

    def save_checkpoints(self, state: dict[str, Any]) -> None:
        """Store the JSON-safe chat checkpoint state for later runs."""
        self._checkpoints = json.loads(json.dumps(state))

    def load_checkpoints(self) -> dict[str, Any] | None:
        """Return a copy of the stored chat checkpoint state, if any."""
        if self._checkpoints is None:
            return None
        return json.loads(json.dumps(self._checkpoints))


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

    def save_checkpoints(self, state: dict[str, Any]) -> None:
        """Store the JSON-safe chat checkpoint state in Neon."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO qb_checkpoints (id, payload)
                    VALUES ('main', %s::jsonb)
                    ON CONFLICT (id) DO UPDATE SET payload = EXCLUDED.payload
                    """,
                    (json.dumps(state),),
                )
            conn.commit()

    def load_checkpoints(self) -> dict[str, Any] | None:
        """Return the stored chat checkpoint state from Neon, if any."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT payload FROM qb_checkpoints WHERE id = 'main'")
                row = cur.fetchone()
        return dict(row[0]) if row and row[0] else None


def get_repository() -> InMemoryRepository | NeonRepository:
    """Return NeonRepository when DATABASE_URL is configured, else InMemoryRepository."""
    load_dotenv()
    db_url = os.getenv("DATABASE_URL", "").strip()
    if db_url:
        return NeonRepository(db_url)
    return InMemoryRepository()
