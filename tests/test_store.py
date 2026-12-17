"""Unit tests for Feature 1: Store tools and privacy (R1 to R18)."""

from __future__ import annotations

from pathlib import Path

from copilot.safety import mask_pii
from copilot.store import Store, normalize_order_id

DATA_DIR = str(Path(__file__).resolve().parent.parent / "data")


def _make_store(today: str = "2026-12-21") -> Store:
    return Store(data_dir=DATA_DIR, today=today)


def test_R1a_normalize_order_id_variants() -> None:
    """R1-a: Common order ID variants normalize to QB-XXXX."""
    assert normalize_order_id("qb1001") == "QB-1001"
    assert normalize_order_id("QB 1001") == "QB-1001"
    assert normalize_order_id("#qb-1001") == "QB-1001"
    assert normalize_order_id("#qb 1001") == "QB-1001"
    assert normalize_order_id("  #QB 1003  ") == "QB-1003"


def test_R1b_invalid_order_id_returns_none() -> None:
    """R1-b: Invalid order IDs return None."""
    assert normalize_order_id("QB-101") is None
    assert normalize_order_id("hello") is None
    assert normalize_order_id("") is None


def test_R2a_get_order_returns_full_details() -> None:
    """R2-a: Looking up QB-1001 returns all fields including enriched items."""
    store = _make_store()
    order = store.get_order("qb1001")

    assert order is not None
    assert order["order_id"] == "QB-1001"
    assert order["customer_name"] == "Ayesha Siddiqui"
    assert order["area"] == "Gulshan-e-Iqbal"
    assert order["status"] == "delivered"
    assert order["placed_on"] == "2026-12-19"
    assert order["delivered_on"] == "2026-12-20"
    assert order["delivery_fee"] == 150
    assert order["total"] == 3020
    assert len(order["items"]) == 2
    assert order["items"][0] == {
        "sku": "F-102",
        "name": "Fresh milk (1 litre)",
        "category": "fresh",
        "qty": 2,
        "price": 260,
        "line_total": 520,
    }
    assert order["items"][1] == {
        "sku": "G-201",
        "name": "Basmati rice (5 kg)",
        "category": "grocery",
        "qty": 1,
        "price": 2350,
        "line_total": 2350,
    }


def test_R2b_unknown_order_returns_none() -> None:
    """R2-b: Unknown order ID returns None."""
    store = _make_store()
    assert store.get_order("QB-9999") is None


def test_R3a_get_order_masks_phone_number() -> None:
    """R3-a: Customer phone shows only first 4 and last 2 digits."""
    store = _make_store()
    order = store.get_order("QB-1001")
    assert order is not None
    assert order["phone"] == "0300-*****67"


def test_R4a_get_order_masks_pii_in_delivery_note() -> None:
    """R4-a: Delivery note in QB-1018 has phone masked as [PHONE]."""
    store = _make_store()
    order = store.get_order("QB-1018")
    assert order is not None
    assert order["note"] == "If I am not home, call my brother on [PHONE]."
    assert "0333-7654321" not in order["note"]


def test_R5a_mask_pii_replaces_all_sensitive_types() -> None:
    """R5-a: mask_pii masks phone, CNIC, email, and card while keeping order IDs and prices."""
    text = (
        "Call 0300-1234567, +92 321 7654321, CNIC 42101-1234567-1, "
        "email ali@example.com, card 4111-2222-3333-4444 for QB-1001 Rs 500"
    )
    masked = mask_pii(text)
    assert masked == (
        "Call [PHONE], [PHONE], CNIC [CNIC], "
        "email [EMAIL], card [CARD] for QB-1001 Rs 500"
    )


def test_R6a_find_products_matches_name_or_sku() -> None:
    """R6-a: Product search matches part of name or SKU case-insensitively."""
    store = _make_store()
    results = store.find_products("milk")
    assert len(results) == 1
    assert results[0]["sku"] == "F-102"
    assert results[0]["name"] == "Fresh milk (1 litre)"
    assert results[0]["category"] == "fresh"
    assert results[0]["price"] == 260
    assert results[0]["in_stock"] is True

    by_sku = store.find_products("f-102")
    assert len(by_sku) == 1
    assert by_sku[0]["sku"] == "F-102"


def test_R6b_find_products_limits_to_5_results() -> None:
    """R6-b: Product search returns at most 5 results."""
    store = _make_store()
    results = store.find_products("a")
    assert len(results) == 5


def test_R6c_find_products_empty_query_returns_empty() -> None:
    """R6-c: Empty or whitespace-only product search returns []."""
    store = _make_store()
    assert store.find_products("") == []
    assert store.find_products("   ") == []


def test_R7a_undelivered_order_not_eligible_for_refund() -> None:
    """R7-a: Non-delivered order QB-1005 is not eligible for refund."""
    store = _make_store()
    result = store.check_refund("QB-1005", "G-202", "damaged")
    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R8a_sku_not_in_order_not_eligible() -> None:
    """R8-a: Item SKU not in order QB-1001 is not eligible."""
    store = _make_store()
    result = store.check_refund("QB-1001", "E-401", "damaged")
    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R8b_sku_matching_is_case_insensitive() -> None:
    """R8-b: Lowercase SKU matches order item."""
    store = _make_store()
    result = store.check_refund("QB-1001", "f-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R9a_reason_accepts_case_and_spaces() -> None:
    """R9-a: Mixed-case reason with spaces is accepted."""
    store = _make_store()
    result = store.check_refund("QB-1003", "E-401", "Not working")
    assert result["eligible"] is True
    assert result["amount"] == 6500


def test_R9b_unknown_reason_is_refused() -> None:
    """R9-b: Unknown refund reason is refused with amount 0."""
    store = _make_store()
    result = store.check_refund("QB-1003", "E-401", "broken")
    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R10a_changed_mind_refused_for_fresh() -> None:
    """R10-a: changed_mind is refused for fresh items."""
    store = _make_store()
    result = store.check_refund("QB-1001", "F-102", "changed_mind")
    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R10b_changed_mind_refused_for_electronics() -> None:
    """R10-b: changed_mind is refused for electronics items."""
    store = _make_store()
    result = store.check_refund("QB-1003", "E-401", "changed_mind")
    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R11a_fresh_day_1_is_eligible() -> None:
    """R11-a: Fresh item on day 1 (QB-1001 delivered 2026-12-20) is eligible."""
    store = _make_store(today="2026-12-21")
    result = store.check_refund("QB-1001", "F-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R11b_fresh_day_2_is_too_late() -> None:
    """R11-b: Fresh item on day 2 (QB-1002 delivered 2026-12-19) is too late."""
    store = _make_store(today="2026-12-21")
    result = store.check_refund("QB-1002", "F-104", "damaged")
    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R11c_non_fresh_day_7_is_eligible() -> None:
    """R11-c: Non-fresh item on day 7 (QB-1003 delivered 2026-12-14) is eligible."""
    store = _make_store(today="2026-12-21")
    result = store.check_refund("QB-1003", "E-401", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 6500


def test_R11d_non_fresh_day_8_is_too_late() -> None:
    """R11-d: Non-fresh item on day 8 (QB-1004 delivered 2026-12-13) is too late."""
    store = _make_store(today="2026-12-21")
    result = store.check_refund("QB-1004", "H-301", "damaged")
    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R12a_refund_excludes_delivery_fee() -> None:
    """R12-a: Refund amount is qty * price and never includes delivery fee."""
    store = _make_store()
    result = store.issue_refund("QB-1001", "F-102", "expired")
    assert result["ok"] is True
    assert result["amount"] == 520


def test_R13a_item_cannot_be_refunded_twice() -> None:
    """R13-a: Same item line cannot be refunded more than once."""
    store = _make_store()
    first = store.issue_refund("QB-1003", "E-401", "damaged")
    assert first["ok"] is True

    second_check = store.check_refund("QB-1003", "E-401", "damaged")
    assert second_check["eligible"] is False
    assert second_check["amount"] == 0

    second_issue = store.issue_refund("QB-1003", "E-401", "damaged")
    assert second_issue["ok"] is False
    assert len(store.list_refunds()) == 1


def test_R14a_refused_refund_uses_no_number() -> None:
    """R14-a: Refused refund attempt does not consume a refund ID number."""
    store = _make_store()
    r1 = store.issue_refund("QB-1001", "F-102", "damaged")
    assert r1 == {"ok": True, "refund_id": "RF-0001", "amount": 520}

    refused = store.issue_refund("QB-1004", "H-301", "damaged")
    assert refused["ok"] is False

    r2 = store.issue_refund("QB-1003", "E-401", "damaged")
    assert r2 == {"ok": True, "refund_id": "RF-0002", "amount": 6500}
    assert len(store.list_refunds()) == 2


def test_R15a_create_ticket_normalizes_order_id() -> None:
    """R15-a: Valid ticket with variant order ID normalizes order_id and succeeds."""
    store = _make_store()
    res = store.create_ticket("Rider was late", "delivery_problem", "normal", order_id="qb1001")
    assert res == {"ok": True, "ticket_id": "T-0001"}
    tickets = store.list_tickets()
    assert len(tickets) == 1
    assert tickets[0]["order_id"] == "QB-1001"


def test_R15b_create_ticket_rejects_bad_summary_or_unknown_order() -> None:
    """R15-b: Ticket with empty/long summary or unknown order_id is refused."""
    store = _make_store()
    assert store.create_ticket("", "other", "low")["ok"] is False
    assert store.create_ticket("x" * 201, "other", "low")["ok"] is False
    assert store.create_ticket("Missing parcel", "other", "low", order_id="QB-9999")["ok"] is False
    assert store.list_tickets() == []


def test_R16a_create_ticket_rejects_invalid_category_or_priority() -> None:
    """R16-a: Ticket with invalid category or priority is refused."""
    store = _make_store()
    assert store.create_ticket("Help", "shipping", "normal")["ok"] is False
    assert store.create_ticket("Help", "other", "critical")["ok"] is False
    assert store.list_tickets() == []


def test_R17a_ticket_ids_increment_sequentially() -> None:
    """R17-a: Sequential tickets receive T-0001, T-0002."""
    store = _make_store()
    t1 = store.create_ticket("First issue", "complaint", "high")
    t2 = store.create_ticket("Second issue", "product_question", "low")
    assert t1 == {"ok": True, "ticket_id": "T-0001"}
    assert t2 == {"ok": True, "ticket_id": "T-0002"}
    assert [t["ticket_id"] for t in store.list_tickets()] == ["T-0001", "T-0002"]


def test_R18a_separate_stores_do_not_share_state() -> None:
    """R18-a: Separate Store instances keep independent tickets and refunds."""
    store_a = _make_store()
    store_b = _make_store()

    store_a.create_ticket("Issue A", "other", "normal")
    store_a.issue_refund("QB-1001", "F-102", "damaged")

    assert len(store_a.list_tickets()) == 1
    assert len(store_a.list_refunds()) == 1
    assert store_b.list_tickets() == []
    assert store_b.list_refunds() == []
