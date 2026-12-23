from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii

_ORDER_ID_RE = re.compile(r"^\s*#?\s*qb[ -]?(\d{4})\s*$", re.IGNORECASE)
_ALL_CATEGORIES = frozenset({"fresh", "grocery", "household", "electronics"})
_REASON_CATEGORIES: dict[str, frozenset[str]] = {
    "damaged": _ALL_CATEGORIES,
    "wrong_item": _ALL_CATEGORIES,
    "missing": _ALL_CATEGORIES,
    "expired": frozenset({"fresh", "grocery"}),
    "not_working": frozenset({"electronics"}),
    "changed_mind": frozenset({"grocery", "household"}),
}
_TICKET_CATEGORIES = frozenset(
    {
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    }
)
_TICKET_PRIORITIES = frozenset({"low", "normal", "high", "urgent"})


def _normalize_reason(reason: str) -> str | None:
    """Normalize a refund reason (case, spaces, dashes) or return None if invalid."""
    if not isinstance(reason, str):
        return None
    cleaned = re.sub(r"[\s-]+", "_", reason.strip().lower())
    return cleaned if cleaned in _REASON_CATEGORIES else None


def normalize_order_id(text: str) -> str | None:
    """Normalize valid order ID variants (e.g. 'qb1001', '#qb 1001') to 'QB-1001'."""
    if not isinstance(text, str):
        return None
    match = _ORDER_ID_RE.match(text)
    if not match:
        return None
    return f"QB-{match.group(1)}"


def _mask_phone(phone: str) -> str:
    """Mask a phone number so only the first 4 and last 2 digits are visible."""
    if len(phone) >= 7 and phone[4] in ("-", " "):
        return f"{phone[:5]}*****{phone[-2:]}"
    if len(phone) >= 6:
        return f"{phone[:4]}*****{phone[-2:]}"
    return phone


class Store:
    """In-memory QuickBasket store backed by JSON catalog and order files."""

    def __init__(self, data_dir: str | Path = "data", today: str | None = None, db_path: str | None = None) -> None:
        base = Path(data_dir)
        orders_raw: list[dict[str, Any]] = json.loads(
            (base / "orders.json").read_text(encoding="utf-8")
        )
        products_raw: list[dict[str, Any]] = json.loads(
            (base / "products.json").read_text(encoding="utf-8")
        )

        self._orders: dict[str, dict[str, Any]] = {
            order["order_id"]: order for order in orders_raw
        }
        self._products: list[dict[str, Any]] = products_raw
        self._products_by_sku: dict[str, dict[str, Any]] = {
            product["sku"].upper(): product for product in products_raw
        }
        self.today: str = today if today is not None else store_today()
        self._tickets: list[dict[str, Any]] = []
        self._refunds: list[dict[str, Any]] = []
        self._db_path = str(db_path) if db_path else None
        if self._db_path:
            self._init_db()
            self._load_persisted()

    def _connect(self):
        import sqlite3
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        assert self._db_path
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS refunds (
                    refund_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    sku TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS phase1_tickets (
                    ticket_id TEXT PRIMARY KEY,
                    summary TEXT NOT NULL,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    order_id TEXT
                )
                """
            )
            conn.commit()

    def _load_persisted(self) -> None:
        with self._connect() as conn:
            rows = conn.execute("SELECT refund_id, order_id, sku, reason, amount FROM refunds ORDER BY rowid ASC").fetchall()
            self._refunds = [dict(r) for r in rows]
            try:
                trows = conn.execute("SELECT ticket_id, summary, category, priority, order_id FROM phase1_tickets ORDER BY rowid ASC").fetchall()
                self._tickets = [dict(r) for r in trows]
            except Exception:
                pass

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        """Return masked, enriched order details for a valid order ID, or None."""
        norm_id = normalize_order_id(order_id)
        if norm_id is None:
            return None
        raw = self._orders.get(norm_id)
        if raw is None:
            return None

        items: list[dict[str, Any]] = []
        for item in raw["items"]:
            product = self._products_by_sku.get(item["sku"].upper(), {})
            qty = int(item["qty"])
            price = int(item["price"])
            items.append(
                {
                    "sku": item["sku"],
                    "name": product.get("name", item["sku"]),
                    "category": product.get("category", "unknown"),
                    "qty": qty,
                    "price": price,
                    "line_total": qty * price,
                }
            )

        return {
            "order_id": raw["order_id"],
            "customer_name": raw["customer_name"],
            "phone": _mask_phone(raw["phone"]),
            "area": raw["area"],
            "note": mask_pii(raw.get("note", "")),
            "status": raw["status"],
            "placed_on": raw["placed_on"],
            "delivered_on": raw["delivered_on"],
            "items": items,
            "delivery_fee": raw.get("delivery_fee", 0),
            "total": raw["total"],
        }

    def find_products(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Find in-stock products whose name or SKU contains the query."""
        if not query or not query.strip():
            return []
        q = query.strip().lower()
        matches: list[dict[str, Any]] = []
        for product in self._products:
            if not product.get("in_stock", False):
                continue
            name = str(product.get("name", "")).lower()
            sku = str(product.get("sku", "")).lower()
            if q in name or q in sku:
                matches.append(
                    {
                        "sku": product["sku"],
                        "name": product["name"],
                        "category": product["category"],
                        "price": product["price"],
                        "in_stock": product["in_stock"],
                    }
                )
                if len(matches) >= limit:
                    break
        return matches

    def _is_already_refunded(self, order_id: str, sku: str) -> bool:
        return any(
            r["order_id"] == order_id and r["sku"].upper() == sku.upper()
            for r in self._refunds
        )

    def check_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        """Check whether an item line is eligible for a refund and return the amount."""
        norm_id = normalize_order_id(order_id)
        raw = self._orders.get(norm_id) if norm_id else None
        if raw is None:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"No order found with ID {order_id}.",
            }

        sku_upper = sku.strip().upper()
        item = next(
            (i for i in raw["items"] if str(i["sku"]).upper() == sku_upper),
            None,
        )
        if item is None:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Item {sku} was not found in order {raw['order_id']}.",
            }

        norm_reason = _normalize_reason(reason)
        if norm_reason is None:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Invalid refund reason: {reason}.",
            }

        product = self._products_by_sku.get(sku_upper, {})
        category = product.get("category", "unknown")
        allowed = _REASON_CATEGORIES.get(norm_reason, frozenset())
        if category not in allowed:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Reason '{norm_reason}' is not allowed for category '{category}'.",
            }

        if raw["status"] != "delivered":
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Order {raw['order_id']} is not delivered (status: {raw['status']}).",
            }

        delivered_on = date.fromisoformat(raw["delivered_on"])
        today = date.fromisoformat(self.today)
        days_since = (today - delivered_on).days
        window = 1 if category == "fresh" else 7
        if days_since > window:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Refund window expired for {raw['order_id']} ({days_since} days since delivery, limit {window}).",
            }

        if self._is_already_refunded(raw["order_id"], item["sku"]):
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Item {item['sku']} on order {raw['order_id']} was already refunded.",
            }

        amount = int(item["qty"]) * int(item["price"])
        return {
            "eligible": True,
            "amount": amount,
            "message": f"Eligible for refund of Rs {amount}.",
        }

    def issue_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        """Re-check all refund rules and record a refund if eligible."""
        check = self.check_refund(order_id, sku, reason)
        if not check["eligible"]:
            return {"ok": False, "error": check["message"]}

        norm_id = normalize_order_id(order_id)
        raw = self._orders[norm_id]  # safe: check_refund already validated
        sku_upper = sku.strip().upper()
        item = next(i for i in raw["items"] if str(i["sku"]).upper() == sku_upper)
        norm_reason = _normalize_reason(reason)
        amount = int(check["amount"])

        refund_id = f"RF-{len(self._refunds) + 1:04d}"
        record = {
            "refund_id": refund_id,
            "order_id": raw["order_id"],
            "sku": str(item["sku"]).upper(),
            "reason": norm_reason,
            "amount": amount,
        }
        self._refunds.append(record)
        if self._db_path:
            with self._connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO refunds(refund_id, order_id, sku, reason, amount) VALUES (?, ?, ?, ?, ?)",
                    (refund_id, record["order_id"], record["sku"], record["reason"], amount),
                )
                conn.commit()
        return {"ok": True, "refund_id": refund_id, "amount": amount}

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return a copy of all recorded refunds for this store."""
        return [dict(r) for r in self._refunds]

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate and create a support ticket, returning its T-XXXX ID."""
        if not isinstance(summary, str):
            return {"ok": False, "error": "Summary must be text."}
        clean_summary = summary.strip()
        if not clean_summary or len(clean_summary) > 200:
            return {
                "ok": False,
                "error": "Summary must be between 1 and 200 characters.",
            }

        if category not in _TICKET_CATEGORIES:
            return {"ok": False, "error": f"Invalid ticket category: {category}."}
        if priority not in _TICKET_PRIORITIES:
            return {"ok": False, "error": f"Invalid ticket priority: {priority}."}

        norm_order_id: str | None = None
        if order_id is not None:
            order = self.get_order(order_id)
            if order is None:
                return {"ok": False, "error": f"Unknown order ID: {order_id}."}
            norm_order_id = order["order_id"]

        ticket_id = f"T-{len(self._tickets) + 1:04d}"
        ticket = {
            "ticket_id": ticket_id,
            "summary": clean_summary,
            "category": category,
            "priority": priority,
            "order_id": norm_order_id,
        }
        self._tickets.append(ticket)
        if self._db_path:
            with self._connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO phase1_tickets(ticket_id, summary, category, priority, order_id) VALUES (?, ?, ?, ?, ?)",
                    (ticket_id, clean_summary, category, priority, norm_order_id),
                )
                conn.commit()
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return a copy of all recorded tickets for this store."""
        return [dict(t) for t in self._tickets]

    def restore_records(
        self,
        tickets: list[dict[str, Any]],
        refunds: list[dict[str, Any]],
    ) -> None:
        """Load previously saved tickets and refunds into a fresh store."""
        if not self._tickets:
            self._tickets = [dict(t) for t in tickets]
        if not self._refunds:
            self._refunds = [dict(r) for r in refunds]
