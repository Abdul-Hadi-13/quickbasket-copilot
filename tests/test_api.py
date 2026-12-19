"""API tests for web portals (fake model only)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from copilot.api import create_app
from copilot.store import Store
from tests.fakes import FakeChatModel

DATA_DIR = str(Path(__file__).resolve().parent.parent / "data")
STAFF_PASSWORD = "test-staff-pass"


def _client(
    tmp_path: Path,
    responses: list | None = None,
    staff_password: str | None = STAFF_PASSWORD,
) -> TestClient:
    fake = FakeChatModel(responses=responses or [AIMessage(content="Hello from QuickBasket.")])
    app = create_app(
        model=fake,
        data_dir=DATA_DIR,
        log_path=str(tmp_path / "log.jsonl"),
        staff_password=staff_password,
    )
    return TestClient(app)


def _staff_headers(client: TestClient, password: str = STAFF_PASSWORD) -> dict[str, str]:
    r = client.post("/api/staff/login", json={"password": password})
    assert r.status_code == 200
    token = r.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_WP6a_health_endpoint(tmp_path: Path) -> None:
    """WP6-a: health endpoint returns ok."""
    client = _client(tmp_path)
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True


def test_WP1a_customer_chat_returns_reply(tmp_path: Path) -> None:
    """WP1-a: customer chat returns a final reply and thread id."""
    fake = FakeChatModel(responses=[AIMessage(content="Order QB-1005 is out for delivery.")])
    app = create_app(model=fake, data_dir=DATA_DIR, log_path=str(tmp_path / "log.jsonl"), staff_password=STAFF_PASSWORD)
    client = TestClient(app)

    r = client.post("/api/chat", json={"message": "Where is my order QB-1005?", "role": "customer"})
    assert r.status_code == 200
    data = r.json()
    assert data["thread_id"]
    assert "QB-1005" in data["reply"] or data["reply"]
    assert data["pending_approval"] is None
    assert data["blocked"] is False


def _refund_fake() -> FakeChatModel:
    return FakeChatModel(
        responses=[
            AIMessage(content="", tool_calls=[{
                "name": "issue_refund",
                "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
                "id": "call_issue",
            }]),
            AIMessage(content="Refund RF-0001 issued for QB-1001 (F-102)."),
        ]
    )


def test_WP3a_resume_approve_records_refund(tmp_path: Path) -> None:
    """WP3-a: staff approve resumes HITL and records refund."""
    app = create_app(model=_refund_fake(), data_dir=DATA_DIR, log_path=str(tmp_path / "log.jsonl"), staff_password=STAFF_PASSWORD)
    client = TestClient(app)
    headers = _staff_headers(client)

    start = client.post("/api/chat", json={"message": "Refund damaged F-102 from QB-1001"})
    assert start.status_code == 200
    body = start.json()
    assert body["pending_approval"] is not None
    assert body["pending_approval"]["args"]["order_id"] == "QB-1001"

    resumed = client.post(
        "/api/chat/resume",
        json={"thread_id": body["thread_id"], "approve": True, "reason": "Approved by staff"},
        headers=headers,
    )
    assert resumed.status_code == 200
    data = resumed.json()
    assert data["pending_approval"] is None
    assert "RF-0001" in data["reply"] or "refund" in data["reply"].lower()

    refunds = client.get("/api/refunds", headers=headers)
    assert refunds.status_code == 200
    assert any(r["order_id"] == "QB-1001" and r["sku"] == "F-102" for r in refunds.json()["items"])


def test_WP3b_resume_reject_does_not_record_refund(tmp_path: Path) -> None:
    """WP3-b: staff reject resumes HITL and does not record refund."""
    app = create_app(model=_refund_fake(), data_dir=DATA_DIR, log_path=str(tmp_path / "log.jsonl"), staff_password=STAFF_PASSWORD)
    client = TestClient(app)
    headers = _staff_headers(client)

    start = client.post("/api/chat", json={"message": "Refund damaged F-102 from QB-1001"})
    body = start.json()
    assert body["pending_approval"] is not None

    resumed = client.post(
        "/api/chat/resume",
        json={"thread_id": body["thread_id"], "approve": False, "reason": "Not eligible"},
        headers=headers,
    )
    assert resumed.status_code == 200
    data = resumed.json()
    assert data["pending_approval"] is None

    refunds = client.get("/api/refunds", headers=headers)
    assert refunds.status_code == 200
    assert not any(r["order_id"] == "QB-1001" and r["sku"] == "F-102" for r in refunds.json()["items"])


def test_WP3c_resume_requires_staff_auth(tmp_path: Path) -> None:
    """Staff-only endpoint rejects missing/invalid token."""
    client = _client(tmp_path)
    r = client.post("/api/chat/resume", json={"thread_id": "x", "approve": True, "reason": "ok"})
    assert r.status_code == 401


def test_WP3d_pending_approvals_visible_to_staff(tmp_path: Path) -> None:
    """Staff can see pending refund approvals with order details."""
    app = create_app(model=_refund_fake(), data_dir=DATA_DIR, log_path=str(tmp_path / "log.jsonl"), staff_password=STAFF_PASSWORD)
    client = TestClient(app)
    headers = _staff_headers(client)

    start = client.post("/api/chat", json={"message": "Refund damaged F-102 from QB-1001"})
    assert start.json()["pending_approval"] is not None

    pending = client.get("/api/approvals", headers=headers)
    assert pending.status_code == 200
    items = pending.json()["items"]
    assert any(i["order_id"] == "QB-1001" and i["sku"] == "F-102" for i in items)


def test_WP4a_logs_tickets_refunds_visible(tmp_path: Path) -> None:
    """WP4-a: staff can view log summary, recent logs, tickets and refunds."""
    log_path = tmp_path / "log.jsonl"
    log_path.write_text(
        "\n".join([
            json.dumps({"time": "2026-12-19T10:00:00+00:00", "event": "message_in", "text": "hello"}),
            json.dumps({"time": "2026-12-19T10:00:01+00:00", "event": "tool_call", "tool": "get_order", "ok": True}),
        ]),
        encoding="utf-8",
    )

    app = create_app(
        model=_refund_fake(),
        data_dir=DATA_DIR,
        log_path=str(log_path),
        staff_password=STAFF_PASSWORD,
    )
    client = TestClient(app)
    headers = _staff_headers(client)

    # Seed a ticket directly in the store behind the API so the staff view has data.
    # (The copilot tool contract is covered in tests/test_agent.py.)
    ticket_store = Store(data_dir=DATA_DIR, today="2026-12-21")
    ticket_store.create_ticket(
        summary="Late delivery complaint",
        category="delivery_problem",
        priority="normal",
        order_id="QB-1005",
    )

    summary = client.get("/api/logs/summary", headers=headers)
    assert summary.status_code == 200
    summary_data = summary.json()
    assert "messages_in" in summary_data and "tool_calls" in summary_data

    logs = client.get("/api/logs?last=5", headers=headers)
    assert logs.status_code == 200
    assert len(logs.json()["items"]) == 2

    refunds = client.get("/api/refunds", headers=headers)
    assert refunds.status_code == 200
    assert "items" in refunds.json()

    # Also confirm the tickets endpoint returns a list (seeded via Store in Feature 1 tests).
    tickets = client.get("/api/tickets", headers=headers)
    assert tickets.status_code == 200
    assert "items" in tickets.json()


def test_WP4b_order_product_lookup_masked(tmp_path: Path) -> None:
    """WP4-b: staff can look up a masked order and search products."""
    client = _client(tmp_path)
    headers = _staff_headers(client)

    order = client.get("/api/orders/QB-1001", headers=headers)
    assert order.status_code == 200
    data = order.json()
    assert data["order_id"] == "QB-1001"
    assert "0300-1234567" not in json.dumps(data)
    assert "[PHONE]" in json.dumps(data) or "***" in json.dumps(data)

    products = client.get("/api/products?q=milk", headers=headers)
    assert products.status_code == 200
    items = products.json()["items"]
    assert any("milk" in p["name"].lower() for p in items)


def test_WP4c_staff_data_requires_auth(tmp_path: Path) -> None:
    """Staff data endpoints are not public."""
    client = _client(tmp_path)
    for path in ("/api/logs/summary", "/api/logs", "/api/tickets", "/api/refunds", "/api/orders/QB-1001", "/api/products?q=milk"):
        r = client.get(path)
        assert r.status_code == 401, path
