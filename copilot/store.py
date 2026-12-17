"""Plain-Python store data, order lookup, product search, refunds, and tickets."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii

_ORDER_ID_RE = re.compile(r"^\s*#?\s*qb[ -]?(\d{4})\s*$", re.IGNORECASE)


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
