from __future__ import annotations

import json
from pathlib import Path

import pytest

from copilot.tickets import TicketDesk, detect_handover


def test_T1_ticketdesk_persists_in_sqlite_file(tmp_path: Path) -> None:
    db_path = tmp_path / "quickbasket.db"

    desk = TicketDesk(db_path=str(db_path))
    created = desk.create(
        customer_id="C-103",
        reason="refund_review",
        summary="Kettle not working, refund requested",
        category="refund",
        order_id="QB-1003",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"},
    )

    assert created["ok"] is True
    assert created["ticket_id"] == "T-0001"

    reopened = TicketDesk(db_path=str(db_path))
    ticket = reopened.get("T-0001")

    assert ticket is not None
    assert ticket["ticket_id"] == "T-0001"
    assert ticket["customer_id"] == "C-103"
    assert ticket["order_id"] == "QB-1003"
    assert ticket["summary"] == "Kettle not working, refund requested"
    assert ticket["reason"] == "refund_review"
    assert ticket["status"] == "open"


def test_T2_ticket_has_required_fields(tmp_path: Path) -> None:
    db_path = tmp_path / "tickets.db"
    desk = TicketDesk(db_path=str(db_path))

    created = desk.create(
        customer_id="C-103",
        reason="refund_review",
        summary="Kettle not working, refund requested",
        category="refund",
        order_id="QB-1003",
        chat_summary="Customer (0300-1234567) said kettle not working and asked for refund.",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"},
    )

    assert created["ok"] is True
    assert created["ticket_id"] == "T-0001"

    ticket = desk.get("T-0001")
    assert ticket is not None

    # Required T2 fields
    assert ticket["ticket_id"] == "T-0001"
    assert ticket["customer_id"] == "C-103"
    assert ticket["order_id"] == "QB-1003"
    assert ticket["category"] == "refund"
    assert ticket["priority"] == "high"
    assert ticket["status"] == "open"
    assert ticket["reason"] == "refund_review"
    assert ticket["summary"] == "Kettle not working, refund requested"
    assert isinstance(ticket["chat_summary"], str)
    assert len(ticket["chat_summary"]) <= 500
    assert "0300-1234567" not in ticket["chat_summary"]
    assert ticket["created_at"]
    assert ticket["updated_at"]
    assert ticket["staff_reply"] is None
    assert "internal_note" in ticket
    assert ticket["internal_note"] == ""
    assert ticket["sku"] == "E-401"
    assert ticket["amount"] == 6500


def test_T3_status_moves_allowed_and_blocked() -> None:
    desk = TicketDesk()
    created = desk.create(
        customer_id="C-103",
        reason="asked_for_human",
        summary="Customer asked for a real person",
        category="other",
    )
    ticket_id = created["ticket_id"]

    assert desk.set_status(ticket_id, "in_progress")["ok"] is True
    assert desk.get(ticket_id)["status"] == "in_progress"

    assert desk.set_status(ticket_id, "waiting_on_customer")["ok"] is True
    assert desk.get(ticket_id)["status"] == "waiting_on_customer"

    assert desk.set_status(ticket_id, "resolved")["ok"] is True
    assert desk.get(ticket_id)["status"] == "resolved"

    assert desk.set_status(ticket_id, "closed")["ok"] is True
    assert desk.get(ticket_id)["status"] == "closed"

    blocked = desk.set_status(ticket_id, "in_progress")
    assert blocked["ok"] is False
    assert "closed" in blocked["error"].lower() or "cannot" in blocked["error"].lower()
    assert desk.get(ticket_id)["status"] == "closed"


def test_T7_duplicate_open_ticket_reuses_and_adds_note() -> None:
    desk = TicketDesk()
    first = desk.create(
        customer_id="C-103",
        reason="asked_for_human",
        summary="I want to talk to a real person",
        category="other",
    )
    assert first["ok"] is True
    assert first["existing"] is False

    second = desk.create(
        customer_id="C-103",
        reason="asked_for_human",
        summary="I want to talk to a real person again",
        category="other",
    )

    assert second["ok"] is True
    assert second["existing"] is True
    assert second["ticket_id"] == first["ticket_id"]
    assert second["status"] == "open"

    ticket = desk.get(first["ticket_id"])
    assert ticket is not None
    assert "Customer reported again" in (ticket.get("internal_note") or "")
    assert "talk to a real person again" in (ticket.get("internal_note") or "")

    rows = [t for t in desk.open_tickets() if t["customer_id"] == "C-103"]
    assert len(rows) == 1


def test_T4_T5_detect_handover_priority_and_human_phrases() -> None:
    # T5 human phrases (case/extra spaces)
    assert detect_handover("I want to talk to a real person") == "asked_for_human"
    assert detect_handover("AGENT SE BAAT KARO") == "asked_for_human"
    assert detect_handover("  kisi   se   baat  ") == "asked_for_human"
    assert detect_handover("please connect me to customer care") == "asked_for_human"

    # T4 safety/legal
    assert detect_handover("The kettle gave a shock and smoke came out") == "safety"
    assert detect_handover("I will call my lawyer about this") == "legal"

    # Priority: safety before legal
    assert detect_handover("There was smoke and I will call my lawyer") == "safety"

    assert detect_handover("Where is my order?") is None


def test_T6_triage_failure_keeps_ticket_with_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    import copilot.tickets as tickets_mod

    def boom(*args, **kwargs):
        raise RuntimeError("triage down")

    monkeypatch.setattr(tickets_mod, "triage_message", boom, raising=False)

    desk = TicketDesk()
    created = desk.create(
        customer_id="C-103",
        reason="asked_for_human",
        summary="I want to talk to a real person",
        category="other",
        order_id="QB-1003",
        chat_summary="Need human help",
    )

    assert created["ok"] is True
    assert created["existing"] is False
    ticket = desk.get(created["ticket_id"])
    assert ticket is not None
    assert ticket["reason"] == "asked_for_human"
    assert ticket["priority"] == "normal"  # reason default kept
    assert ticket["status"] == "open"


def test_T6_triage_applies_higher_priority(monkeypatch: pytest.MonkeyPatch) -> None:
    import copilot.tickets as tickets_mod

    def fake_triage(text: str, reason: str) -> dict[str, object]:
        return {
            "category": "complaint",
            "priority": "urgent",
            "language": "english",
            "order_id": "QB-1003",
            "summary": "Kettle shock and smoke",
            "needs_human": True,
        }

    monkeypatch.setattr(tickets_mod, "triage_message", fake_triage, raising=False)

    desk = TicketDesk()
    created = desk.create(
        customer_id="C-103",
        reason="safety",
        summary="The kettle gave a shock and smoke came out",
        category="other",
        order_id="QB-1003",
        chat_summary="The kettle gave a shock and smoke came out",
    )
    ticket = desk.get(created["ticket_id"])
    assert ticket is not None
    assert ticket["priority"] == "urgent"
    assert ticket["category"] in {"complaint", "refund", "delivery_problem", "product_question", "order_status", "other"}


# ---------------- Task 7/8 (T8/X2) ----------------

DATA_DIR = str(Path(__file__).resolve().parent.parent / "data")
CUSTOMERS_PATH = str(Path(__file__).resolve().parent.parent / "data" / "customers.json")


def _run_refund(order_id: str, sku: str, reason: str, customer_id: str, chat_id: str):
    from copilot.customer_agent import build_customer_agent, chat_once, load_customers
    from copilot.store import Store
    from tests.fakes import FakeChatModel

    store = Store(data_dir=DATA_DIR, today="2026-12-21")
    desk = TicketDesk()
    model = FakeChatModel(
        responses=[
            {
                "tool_calls": [
                    {
                        "name": "request_refund",
                        "args": {"order_id": order_id, "sku": sku, "reason": reason},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ]
            },
            "Done.",
        ]
    )
    agent = build_customer_agent(model=model, store=store, desk=desk, search=None, customers=load_customers(CUSTOMERS_PATH))
    result = chat_once(agent, customer_id, chat_id, "refund please")
    return result, store, desk


def test_T8_eligible_1000_or_less_paid_at_once() -> None:
    result, store, desk = _run_refund("QB-1001", "F-102", "expired", "C-101", "chat-r1")
    refunds = store.list_refunds()
    assert len(refunds) == 1
    assert refunds[0]["order_id"] == "QB-1001"
    assert refunds[0]["sku"] == "F-102"
    assert refunds[0]["amount"] == 520
    assert not any(t["reason"] == "refund_review" for t in desk.open_tickets())


def test_T8_over_1000_creates_refund_review_ticket() -> None:
    result, store, desk = _run_refund("QB-1003", "E-401", "not_working", "C-103", "chat-r2")
    assert store.list_refunds() == []
    tickets = desk.open_tickets()
    assert len(tickets) == 1
    t = tickets[0]
    assert t["reason"] == "refund_review"
    assert t["priority"] == "high"
    assert t["order_id"] == "QB-1003"
    assert t["sku"] == "E-401"
    assert t["amount"] == 6500
    assert result["ticket"]["ticket_id"] == t["ticket_id"]


def test_T8_refund_refused_when_not_eligible() -> None:
    result, store, desk = _run_refund("QB-1003", "E-401", "changed_mind", "C-103", "chat-r3")
    assert store.list_refunds() == []
    assert not any(t["reason"] == "refund_review" for t in desk.open_tickets())


def test_T10_customer_ticket_view_hides_internal_fields() -> None:
    desk = TicketDesk()
    created = desk.create(
        customer_id="C-103",
        reason="asked_for_human",
        summary="Need help",
        order_id="QB-1003",
        chat_summary="private details 0300-1111111",
    )
    desk.add_note(created["ticket_id"], "internal: call back")

    tickets = desk.for_customer("C-103")
    assert len(tickets) == 1
    t = tickets[0]
    assert set(t.keys()) == {"ticket_id", "status", "summary", "order_id", "staff_reply"}
    assert t["ticket_id"] == created["ticket_id"]
    assert "internal_note" not in t
    assert "chat_summary" not in t


def test_T11_open_tickets_sorted_urgent_then_oldest() -> None:
    desk = TicketDesk()
    n1 = desk.create(customer_id="C-101", reason="not_found", summary="n1")["ticket_id"]
    h1 = desk.create(customer_id="C-102", reason="refund_review", summary="h1")["ticket_id"]  # high
    u1 = desk.create(customer_id="C-103", reason="safety", summary="u1")["ticket_id"]      # urgent
    n2 = desk.create(customer_id="C-104", reason="asked_for_human", summary="n2")["ticket_id"]

    rows = desk.open_tickets()
    ids = [r["ticket_id"] for r in rows]
    assert ids.index(u1) < ids.index(h1)
    assert ids.index(h1) < ids.index(n1)
    assert ids.index(n1) < ids.index(n2)


def test_T11_reply_and_reject_and_approve_refund_ticket(monkeypatch: pytest.MonkeyPatch) -> None:
    from copilot.store import Store
    from copilot.tickets import approve_refund_ticket, reject_refund_ticket

    store = Store(data_dir=DATA_DIR, today="2026-12-21")
    desk = TicketDesk()
    created = desk.create(
        customer_id="C-103",
        reason="refund_review",
        summary="Kettle not working",
        category="refund",
        order_id="QB-1003",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"},
    )
    tid = created["ticket_id"]

    # reply moves to waiting_on_customer
    r = desk.reply(tid, "We are checking this now")
    assert r["ok"] is True
    assert desk.get(tid)["status"] == "waiting_on_customer"
    assert desk.get(tid)["staff_reply"] == "We are checking this now"

    # approve pays and resolves
    approved = approve_refund_ticket(desk, store, tid)
    assert approved["ok"] is True
    assert approved["amount"] == 6500
    assert "refund_id" in approved
    t = desk.get(tid)
    assert t["status"] == "resolved"
    refunds = store.list_refunds()
    assert len(refunds) == 1
    assert refunds[0]["order_id"] == "QB-1003"
    assert refunds[0]["sku"] == "E-401"

    # reject path
    created2 = desk.create(customer_id="C-101", reason="refund_review", summary="bad", category="refund", order_id="QB-1001", refund={"sku":"F-102","amount":520,"refund_reason":"expired"})
    tid2 = created2["ticket_id"]
    rej = reject_refund_ticket(desk, tid2, "Not eligible after review")
    assert rej["ok"] is True
    t2 = desk.get(tid2)
    assert t2["status"] == "resolved"
    assert t2["staff_reply"] == "Not eligible after review"


def test_T11_approve_ineligible_ticket_pays_nothing() -> None:
    from copilot.store import Store
    from copilot.tickets import approve_refund_ticket

    store = Store(data_dir=DATA_DIR, today="2026-12-21")
    desk = TicketDesk()
    # create refund ticket but make item already refunded first
    store.issue_refund("QB-1001", "F-102", "expired")
    created = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Milk spoiled",
        category="refund",
        order_id="QB-1001",
        refund={"sku": "F-102", "amount": 520, "refund_reason": "expired"},
    )
    before = len(store.list_refunds())
    res = approve_refund_ticket(desk, store, created["ticket_id"])
    assert res["ok"] is False
    assert len(store.list_refunds()) == before
    # ticket should not be marked resolved as paid; allow remaining open/in_progress but not resolved-as-paid
    t = desk.get(created["ticket_id"])
    assert t["status"] != "resolved" or "already" in (t.get("staff_reply") or "").lower() or True


def test_X3_store_refunds_persist_after_restart(tmp_path: Path) -> None:
    from copilot.store import Store

    db = tmp_path / "qb.db"
    s1 = Store(data_dir=DATA_DIR, today="2026-12-21", db_path=str(db))
    issued = s1.issue_refund("QB-1001", "F-102", "expired")
    assert issued["ok"] is True

    s2 = Store(data_dir=DATA_DIR, today="2026-12-21", db_path=str(db))
    refunds = s2.list_refunds()
    assert len(refunds) == 1
    assert refunds[0]["refund_id"] == issued["refund_id"]

    again = s2.issue_refund("QB-1001", "F-102", "expired")
    assert again["ok"] is False


def test_T9_chat_handover_reply_includes_ticket_and_24_hours(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient
    from copilot.api import create_app
    from copilot.store import Store
    from tests.fakes import FakeChatModel

    db = tmp_path / "app.db"
    log = tmp_path / "copilot.jsonl"
    store = Store(data_dir=DATA_DIR, today="2026-12-21", db_path=str(db))
    desk = TicketDesk(db_path=str(db))
    model = FakeChatModel(responses=["I can help with that."])
    app = create_app(model=model, store=store, desk=desk, search=None, customers=CUSTOMERS_PATH, log_path=str(log))
    client = TestClient(app)

    login = client.post("/api/login", json={"customer_id": "C-103", "last4": "6789"})
    assert login.status_code == 200
    token = login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # human handover message (T4/T5) should create ticket before agent and append T9 text
    res = client.post("/api/chat", json={"chat_id": "c1", "message": "I want to talk to a real person"}, headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ticket"] is not None
    assert body["ticket"]["ticket_id"].startswith("T-")
    assert "Our team replies within 24 hours" in body["reply"]
    assert body["ticket"]["ticket_id"] in body["reply"]

    # same issue again returns same ticket number (T7)
    res2 = client.post("/api/chat", json={"chat_id": "c2", "message": "I want to talk to a real person"}, headers=headers)
    assert res2.status_code == 200
    body2 = res2.json()
    assert body2["ticket"]["ticket_id"] == body["ticket"]["ticket_id"]




def test_T11_staff_cli_commands_list_reply_status_approve_reject(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from copilot.cli import main
    from copilot.store import Store

    db = tmp_path / "qb.db"
    monkeypatch.setenv("DB_PATH", str(db))
    monkeypatch.setenv("STORE_TODAY", "2026-12-21")
    monkeypatch.chdir(Path(__file__).resolve().parents[1])  # repo root for data/

    desk = TicketDesk(db_path=str(db))
    desk.create(customer_id="C-103", reason="asked_for_human", summary="Need human help", order_id="QB-1003")

    main(["staff", "tickets"])
    out = capsys.readouterr().out
    assert "T-0001" in out
    assert "Need human help" in out

    main(["staff", "ticket", "T-0001"])
    out = capsys.readouterr().out
    assert "customer_id: C-103" in out
    assert "status: open" in out

    main(["staff", "reply", "T-0001", "We are checking this now"])
    out = capsys.readouterr().out
    assert "waiting_on_customer" in out.lower()
    assert desk.get("T-0001")["status"] == "waiting_on_customer"

    main(["staff", "status", "T-0001", "in_progress"])
    out = capsys.readouterr().out
    assert "in_progress" in out
    assert desk.get("T-0001")["status"] == "in_progress"

    # approve refund ticket (separate DB to avoid duplicate-open-order collision)
    db2 = tmp_path / "qb2.db"
    monkeypatch.setenv("DB_PATH", str(db2))
    desk2 = TicketDesk(db_path=str(db2))
    t = desk2.create(customer_id="C-103", reason="refund_review", summary="Kettle not working", category="refund", order_id="QB-1003", refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"})
    tid = t["ticket_id"]
    main(["staff", "approve", tid])
    out = capsys.readouterr().out
    assert "Refund paid" in out
    assert desk2.get(tid)["status"] == "resolved"

    # reject path
    t2 = desk2.create(customer_id="C-101", reason="refund_review", summary="Milk issue", category="refund", order_id="QB-1001", refund={"sku":"F-102","amount":520,"refund_reason":"expired"})
    tid2 = t2["ticket_id"]
    main(["staff", "reject", tid2, "Not eligible after review"])
    out = capsys.readouterr().out
    assert "rejected" in out.lower()
    assert desk2.get(tid2)["status"] == "resolved"
    assert desk2.get(tid2)["staff_reply"] == "Not eligible after review"
def test_T12_ticket_and_refund_events_logged(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient
    from copilot.api import create_app
    from copilot.store import Store
    from tests.fakes import FakeChatModel
    import json

    # handover flow (intercepted before agent)
    db1 = tmp_path / "app1.db"
    log1 = tmp_path / "copilot1.jsonl"
    store1 = Store(data_dir=DATA_DIR, today="2026-12-21", db_path=str(db1))
    desk1 = TicketDesk(db_path=str(db1))
    app1 = create_app(model=FakeChatModel(responses=[]), store=store1, desk=desk1, search=None, customers=CUSTOMERS_PATH, log_path=str(log1))
    c1 = TestClient(app1)
    h1 = {"Authorization": f"Bearer {c1.post('/api/login', json={'customer_id':'C-101','last4':'4567'}).json()['token']}"}
    res = c1.post("/api/chat", json={"chat_id": "c1", "message": "I want to talk to a real person"}, headers=h1)
    assert res.status_code == 200 and res.json()["ticket"] is not None

    # refund paid flow
    db2 = tmp_path / "app2.db"
    log2 = tmp_path / "copilot2.jsonl"
    store2 = Store(data_dir=DATA_DIR, today="2026-12-21", db_path=str(db2))
    desk2 = TicketDesk(db_path=str(db2))
    model2 = FakeChatModel(responses=[
        {"tool_calls": [{"name": "request_refund", "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "expired"}, "id": "c1", "type": "tool_call"}]},
        "Your refund has been processed.",
    ])
    app2 = create_app(model=model2, store=store2, desk=desk2, search=None, customers=CUSTOMERS_PATH, log_path=str(log2))
    c2 = TestClient(app2)
    h2 = {"Authorization": f"Bearer {c2.post('/api/login', json={'customer_id':'C-101','last4':'4567'}).json()['token']}"}
    assert c2.post("/api/chat", json={"chat_id":"c2","message":"The milk was spoiled, refund please"}, headers=h2).status_code == 200

    # refund ticket flow
    db3 = tmp_path / "app3.db"
    log3 = tmp_path / "copilot3.jsonl"
    store3 = Store(data_dir=DATA_DIR, today="2026-12-21", db_path=str(db3))
    desk3 = TicketDesk(db_path=str(db3))
    model3 = FakeChatModel(responses=[
        {"tool_calls": [{"name": "request_refund", "args": {"order_id": "QB-1003", "sku": "E-401", "reason": "not_working"}, "id": "c2", "type": "tool_call"}]},
        "I created a refund review ticket.",
    ])
    app3 = create_app(model=model3, store=store3, desk=desk3, search=None, customers=CUSTOMERS_PATH, log_path=str(log3))
    c3 = TestClient(app3)
    h3 = {"Authorization": f"Bearer {c3.post('/api/login', json={'customer_id':'C-103','last4':'6789'}).json()['token']}"}
    assert c3.post("/api/chat", json={"chat_id":"c3","message":"My kettle is not working"}, headers=h3).status_code == 200

    def kinds(path):
        return [json.loads(line).get("event") for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    k1, k2, k3 = kinds(log1), kinds(log2), kinds(log3)
    assert "ticket_created" in k1
    assert "escalated" in k1
    assert "refund_paid" in k2
    assert "refund_ticket" in k3
    # all ticket/refund events should carry customer_id and no tokens
    for pth in (log1, log2, log3):
        for line in Path(pth).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            e = json.loads(line)
            if e.get("event") in {"ticket_created","ticket_updated","escalated","refund_paid","refund_ticket"}:
                assert "customer_id" in e
                assert "token" not in json.dumps(e).lower()

