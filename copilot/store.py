"""Plain-Python store data, order lookup, product search, refunds, and tickets."""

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

    def __init__(self, data_dir: str | Path = "data", today: str | None = None) -> None:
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
            "delivery_fee": int(raw["delivery_fee"]),
            "total": int(raw["total"]),
        }

    def find_products(self, query: str) -> list[dict[str, Any]]:
        """Search products by partial name or SKU (case-insensitive, max 5 results)."""
        if not isinstance(query, str) or not query.strip():
            return []
        needle = query.strip().lower()
        matches: list[dict[str, Any]] = []
        for product in self._products:
            if needle in product["name"].lower() or needle in product["sku"].lower():
                matches.append(
                    {
                        "sku": product["sku"],
                        "name": product["name"],
                        "category": product["category"],
                        "price": int(product["price"]),
                        "in_stock": bool(product["in_stock"]),
                    }
                )
                if len(matches) >= 5:
                    break
        return matches

    def _find_order_item(
        self, order: dict[str, Any], sku: str
    ) -> dict[str, Any] | None:
        if not isinstance(sku, str):
            return None
        target = sku.strip().upper()
        for item in order["items"]:
            if item["sku"].upper() == target:
                return item
        return None

    def _is_already_refunded(self, order_id: str, sku: str) -> bool:
        target_sku = sku.upper()
        return any(
            r["order_id"] == order_id and r["sku"].upper() == target_sku
            for r in self._refunds
        )

    def check_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        """Check whether an item line is eligible for a refund and return the amount."""
        order = self.get_order(order_id)
        if order is None:
            return {"eligible": False, "amount": 0, "message": "Order not found."}

        if order["status"] != "delivered":
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Order {order['order_id']} is not delivered yet (status: {order['status']}).",
            }

        item = self._find_order_item(order, sku)
        if item is None:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Item {sku} is not in order {order['order_id']}.",
            }

        norm_reason = _normalize_reason(reason)
        if norm_reason is None:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Invalid refund reason: {reason}.",
            }

        category = item["category"]
        if category not in _REASON_CATEGORIES[norm_reason]:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Reason '{norm_reason}' is not allowed for {category} items.",
            }

        delivered_on = order["delivered_on"]
        if not delivered_on:
            return {"eligible": False, "amount": 0, "message": "Order has no delivery date."}

        days_since = (date.fromisoformat(self.today) - date.fromisoformat(delivered_on)).days
        max_days = 1 if category == "fresh" else 7
        if days_since < 0 or days_since > max_days:
            return {
                "eligible": False,
                "amount": 0,
                "message": (
                    f"Refund window expired ({days_since} days since delivery; "
                    f"limit for {category} is {max_days} day(s))."
                ),
            }

        if self._is_already_refunded(order["order_id"], item["sku"]):
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Item {item['sku']} on order {order['order_id']} was already refunded.",
            }

        amount = int(item["line_total"])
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

        order = self.get_order(order_id)
        assert order is not None
        item = self._find_order_item(order, sku)
        assert item is not None
        norm_reason = _normalize_reason(reason)
        assert norm_reason is not None

        refund_id = f"RF-{len(self._refunds) + 1:04d}"
        amount = int(check["amount"])
        self._refunds.append(
            {
                "refund_id": refund_id,
                "order_id": order["order_id"],
                "sku": item["sku"],
                "reason": norm_reason,
                "amount": amount,
            }
        )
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
        self._tickets.append(
            {
                "ticket_id": ticket_id,
                "summary": clean_summary,
                "category": category,
                "priority": priority,
                "order_id": norm_order_id,
            }
        )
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
