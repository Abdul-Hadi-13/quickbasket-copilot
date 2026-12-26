"""Regression tests for shared persistent state (audit fixes #1, #2, #3, #5)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from copilot.api import create_app
from copilot.db import InMemoryRepository, SqliteRepository, get_repository
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel

DATA_DIR = str(Path(__file__).resolve().parent.parent / "data")
CUSTOMERS_PATH = str(Path(__file__).resolve().parent.parent / "data" / "customers.json")


def _reply() -> AIMessage:
    return AIMessage(content="I can help with that.")


def _build_app(tmp_path: Path, db_path: Path, log_name: str, repository: object | None = None):
    return create_app(
        model=FakeChatModel(responses=[_reply()]),
        data_dir=DATA_DIR,
        db_path=str(db_path),
        log_path=str(tmp_path / log_name),
        staff_password="staff-test",
        search=None,
        repository=repository,
    )


def test_FIX1_default_app_shares_persistent_ticket_desk(tmp_path: Path) -> None:
    """FIX1: the app builds one shared persistent desk wired into staff endpoints."""
    db_path = tmp_path / "shared.db"
    app = _build_app(tmp_path, db_path, "fix1.jsonl")
    assert isinstance(app.state.desk, TicketDesk)
    assert app.state.desk.db_path == str(db_path)

    app.state.desk.create("C-101", "not_found", "Customer needs help", order_id=None)
    client = TestClient(app)
    login = client.post("/api/staff/login", json={"password": "staff-test"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    listed = client.get("/api/staff/tickets", headers=headers)
    assert listed.status_code == 200
    assert any(t["ticket_id"] == "T-0001" for t in listed.json()["tickets"])
    assert client.get("/api/staff/tickets/T-0001", headers=headers).status_code == 200


def test_FIX2_tickets_and_refunds_survive_app_restart(tmp_path: Path) -> None:
    """FIX2: get_repository(db_path), Store(db_path) and TicketDesk share one SQLite file."""
    db_path = tmp_path / "shared.db"
    repo = get_repository(str(db_path))
    assert isinstance(repo, SqliteRepository)

    app1 = _build_app(tmp_path, db_path, "fix2a.jsonl", repository=repo)
    assert app1.state.desk.create("C-101", "refund_review", "Refund review", order_id="QB-1001")["ok"]
    assert app1.state.store.issue_refund("QB-1001", "F-102", "damaged")["ok"]
    app1.state.repository.sync_refunds(app1.state.store.list_refunds())
    app1.state.repository.sync_tickets(app1.state.store.list_tickets())

    app2 = _build_app(tmp_path, db_path, "fix2b.jsonl", repository=SqliteRepository(str(db_path)))
    client = TestClient(app2)
    login = client.post("/api/staff/login", json={"password": "staff-test"})
    headers = {"Authorization": f"Bearer {login.json()['token']}"}
    assert any(
        t["ticket_id"] == "T-0001"
        for t in client.get("/api/staff/tickets", headers=headers).json()["tickets"]
    )
    assert any(
        r["refund_id"] == "RF-0001"
        for r in client.get("/api/refunds", headers=headers).json()["refunds"]
    )


def test_FIX3_sessions_limits_and_memory_survive_app_restart(tmp_path: Path) -> None:
    """FIX3: customer/staff sessions, G15/G16 counters and checkpoints are repository-backed."""
    db_path = tmp_path / "shared.db"
    repo1 = SqliteRepository(str(db_path))
    app1 = create_app(
        model=FakeChatModel(responses=[_reply()]),
        data_dir=DATA_DIR,
        log_path=str(tmp_path / "fix3a.jsonl"),
        staff_password="staff-test",
        repository=repo1,
        store=Store(data_dir=DATA_DIR, today="2026-12-21"),
        desk=TicketDesk(":memory:"),
        search=None,
        customers=CUSTOMERS_PATH,
    )
    client1 = TestClient(app1)
    staff = client1.post("/api/staff/login", json={"password": "staff-test"}).json()["token"]
    customer = client1.post("/api/login", json={"customer_id": "C-101", "last4": "4567"}).json()["token"]
    assert client1.post(
        "/api/chat",
        json={"chat_id": "chat-1", "message": "Hello"},
        headers={"Authorization": f"Bearer {customer}"},
    ).status_code == 200

    repo2 = SqliteRepository(str(db_path))
    app2 = create_app(
        model=FakeChatModel(responses=[_reply(), _reply()]),
        data_dir=DATA_DIR,
        log_path=str(tmp_path / "fix3b.jsonl"),
        staff_password="staff-test",
        repository=repo2,
        store=Store(data_dir=DATA_DIR, today="2026-12-21"),
        desk=TicketDesk(":memory:"),
        search=None,
        customers=CUSTOMERS_PATH,
        max_messages=1,
    )
    client2 = TestClient(app2)
    staff_headers = {"Authorization": f"Bearer {staff}"}
    customer_headers = {"Authorization": f"Bearer {customer}"}
    assert client2.get("/api/health", headers=staff_headers).status_code == 200
    assert client2.get("/api/approvals", headers=staff_headers).status_code == 200
    # G15 counter from app1 carries over: this restart's first message is already over the limit.
    assert client2.post(
        "/api/chat",
        json={"chat_id": "chat-1", "message": "Follow up"},
        headers=customer_headers,
    ).status_code == 429
    assert repo2.load_checkpoints("customer_agent") is not None


def test_FIX5_staff_portal_password_env_is_accepted(tmp_path: Path, monkeypatch) -> None:
    """FIX5: STAFF_PORTAL_PASSWORD in .env works alongside STAFF_PASSWORD."""
    monkeypatch.delenv("STAFF_PASSWORD", raising=False)
    monkeypatch.setenv("STAFF_PORTAL_PASSWORD", "portal-secret")
    app = create_app(
        model=FakeChatModel(responses=[_reply()]),
        data_dir=DATA_DIR,
        log_path=str(tmp_path / "fix5.jsonl"),
        repository=InMemoryRepository(),
    )
    client = TestClient(app)
    assert client.post("/api/staff/login", json={"password": "portal-secret"}).status_code == 200


def test_FIX5b_staff_login_rate_limit_after_five_wrong_passwords(tmp_path: Path) -> None:
    """FIX5: repeated wrong staff passwords trigger a shared 10-minute lockout."""
    app = create_app(
        model=FakeChatModel(responses=[_reply()]),
        data_dir=DATA_DIR,
        log_path=str(tmp_path / "fix5b.jsonl"),
        staff_password="correct-password",
        repository=InMemoryRepository(),
    )
    client = TestClient(app)
    for _ in range(5):
        assert client.post("/api/staff/login", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/staff/login", json={"password": "correct-password"}).status_code == 429
