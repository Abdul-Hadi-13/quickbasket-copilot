"""Phase 2 Feature 5 API tests (A1-A12), offline."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from langchain_core.messages import AIMessage

from copilot.api import create_app
from copilot.store import Store
from tests.fakes import FakeChatModel, fake_embeddings, memory_vector_store


def _customers() -> dict[str, dict[str, object]]:
    return {
        "C-105": {
            "customer_id": "C-105",
            "name": "Hina Baig",
            "phone": "0382-1679011",
            "area": "Gulistan-e-Jauhar",
            "order_ids": ["QB-1005"],
        }
    }


class _StubDesk:
    def for_customer(self, customer_id: str) -> list[dict[str, object]]:
        return []


class _StubSearch:
    def search(self, query: str) -> dict[str, object]:
        return {"found": False, "results": [], "error": None}


def _make_client(tmp_path: Path, *, responses=None, desk=None, search=None, store=None, model=None) -> TestClient:
    app = create_app(
        model=model or FakeChatModel(responses=responses or [AIMessage(content="Hello from QuickBasket.")]),
        store=store,
        desk=desk or _StubDesk(),
        search=search or _StubSearch(),
        customers=_customers(),
        log_path=str(tmp_path / "copilot.jsonl"),
        frontend_origin="http://localhost:3000",
    )
    return TestClient(app)


def test_A1a_login_success_and_same_error_for_wrong_id_or_digits(tmp_path: Path) -> None:
    """A1-a: valid login returns token/id/name; wrong id and wrong digits get same 401 message."""
    client = _make_client(tmp_path)

    ok = client.post("/api/login", json={"customer_id": "C-105", "last4": "9011"})
    assert ok.status_code == 200
    body = ok.json()
    assert body["customer_id"] == "C-105"
    assert body["name"] == "Hina Baig"
    assert isinstance(body["token"], str) and body["token"]

    bad_id = client.post("/api/login", json={"customer_id": "C-999", "last4": "0000"})
    bad_digits = client.post("/api/login", json={"customer_id": "C-105", "last4": "0000"})

    assert bad_id.status_code == 401
    assert bad_digits.status_code == 401
    assert bad_id.json() == {"detail": "Wrong customer ID or digits."}
    assert bad_digits.json() == {"detail": "Wrong customer ID or digits."}


def test_A2a_token_required_unique_and_logout_invalidates(tmp_path: Path) -> None:
    """A2-a: tokens are unique; protected endpoints need valid token; logout invalidates token."""
    client = _make_client(tmp_path)

    login1 = client.post("/api/login", json={"customer_id": "C-105", "last4": "9011"})
    login2 = client.post("/api/login", json={"customer_id": "C-105", "last4": "9011"})
    assert login1.status_code == 200
    assert login2.status_code == 200
    token1 = login1.json()["token"]
    token2 = login2.json()["token"]
    assert token1 != token2
    assert len(token1) >= 20
    assert len(token2) >= 20

    no_token_chat = client.post("/api/chat", json={"chat_id": "chat-1", "message": "hi"})
    bad_token_chat = client.post(
        "/api/chat",
        json={"chat_id": "chat-1", "message": "hi"},
        headers={"Authorization": "Bearer guessed-token"},
    )
    no_token_tickets = client.get("/api/tickets")
    no_token_logout = client.post("/api/logout")

    assert no_token_chat.status_code == 401
    assert bad_token_chat.status_code == 401
    assert no_token_tickets.status_code == 401
    assert no_token_logout.status_code == 401

    headers = {"Authorization": f"Bearer {token1}"}
    tickets = client.get("/api/tickets", headers=headers)
    logout = client.post("/api/logout", headers=headers)
    assert tickets.status_code == 200
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}

    after_logout = client.get("/api/tickets", headers=headers)
    assert after_logout.status_code == 401


def test_A8a_endpoints_return_contract_shapes(tmp_path: Path) -> None:
    """A8-a: health/login/logout/chat/tickets return contract shapes."""
    client = _make_client(tmp_path, responses=[AIMessage(content="Hi! How can I help with QuickBasket?")])

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    login = client.post("/api/login", json={"customer_id": "C-105", "last4": "9011"})
    assert login.status_code == 200
    login_body = login.json()
    assert set(login_body.keys()) == {"token", "customer_id", "name"}
    assert login_body["customer_id"] == "C-105"
    assert login_body["name"] == "Hina Baig"
    token = login_body["token"]
    headers = {"Authorization": f"Bearer {token}"}

    chat = client.post("/api/chat", json={"chat_id": "chat-1", "message": "Hello"}, headers=headers)
    assert chat.status_code == 200
    chat_body = chat.json()
    assert set(chat_body.keys()) == {"chat_id", "reply", "sources", "ticket"}
    assert chat_body["chat_id"] == "chat-1"
    assert isinstance(chat_body["reply"], str)
    assert isinstance(chat_body["sources"], list)
    assert chat_body["ticket"] is None

    tickets = client.get("/api/tickets", headers=headers)
    assert tickets.status_code == 200
    assert tickets.json() == {"tickets": []}

    logout = client.post("/api/logout", headers=headers)
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}


class StubSearchResult:
    def __init__(self, result):
        self.result = result
    def search(self, query: str):
        return self.result


class StubDeskWithCreate(_StubDesk):
    def __init__(self):
        self.created = []
    def create(self, **kwargs):
        ticket_id = f"T-{len(self.created)+1:04d}"
        rec = {"ticket_id": ticket_id, "status": "open", **kwargs}
        self.created.append(rec)
        return {"ok": True, "ticket_id": ticket_id, "status": "open", "existing": False}
    def get(self, ticket_id):
        for t in self.created:
            if t["ticket_id"] == ticket_id:
                return t
        return None
    def for_customer(self, customer_id: str):
        return [{"ticket_id": t["ticket_id"], "status": t.get("status", "open"), "summary": t.get("summary", ""), "order_id": t.get("order_id"), "staff_reply": t.get("staff_reply")} for t in self.created if t.get("customer_id") == customer_id]
    def add_note(self, ticket_id: str, text: str):
        return {"ok": True}


def test_A9a_chat_reply_includes_sources_and_ticket(tmp_path: Path) -> None:
    """A9-a: chat includes sources when used and ticket when created/found."""
    search = StubSearchResult({
        "found": True,
        "results": [{
            "text": "Our riders carry a card machine. Debit and credit cards are accepted at your door.",
            "source": "Payment methods › Card on delivery",
            "file": "06-payment-methods.md",
            "score": 0.9,
        }],
        "error": None,
    })
    desk = _StubDesk()
    client = _make_client(tmp_path, search=search, desk=desk, responses=[
        AIMessage(content="", tool_calls=[{"name": "search_help", "args": {"query": "Can I pay with card?"}, "id": "s1"}]),
        AIMessage(content="Yes. From: Payment methods › Card on delivery. Our riders carry a card machine."),
    ])
    login = client.post("/api/login", json={"customer_id": "C-105", "last4": "9011"})
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    r = client.post("/api/chat", json={"chat_id": "chat-1", "message": "Can I pay with card?"}, headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert "Payment methods › Card on delivery" in body["sources"]
    assert body["ticket"] is None

    desk2 = StubDeskWithCreate()
    client2 = _make_client(tmp_path, search=_StubSearch(), desk=desk2, responses=[
        AIMessage(content="", tool_calls=[{"name": "search_help", "args": {"query": "Do you sell cars?"}, "id": "s2"}]),
        AIMessage(content="", tool_calls=[{"name": "create_ticket", "args": {"summary": "Customer asked about cars", "reason": "not_found", "order_id": None}, "id": "t1"}]),
        AIMessage(content="I could not find that in QuickBasket help. Ticket T-0001 is open. Our team replies within 24 hours."),
    ])
    login2 = client2.post("/api/login", json={"customer_id": "C-105", "last4": "9011"})
    headers2 = {"Authorization": f"Bearer {login2.json()['token']}"}
    r2 = client2.post("/api/chat", json={"chat_id": "chat-2", "message": "Do you sell cars?"}, headers=headers2)
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert "T-0001" in body2["reply"]
    assert "open" in body2["reply"].lower()
    assert body2["reply"].rstrip().endswith("Our team replies within 24 hours.")


def test_A10a_missing_or_bad_token_401_and_cors_origin(tmp_path: Path) -> None:
    """A10-a: protected endpoints reject missing/bad token; CORS allows configured origin."""
    client = _make_client(tmp_path)

    assert client.post("/api/chat", json={"chat_id": "chat-1", "message": "hi"}).status_code == 401
    assert client.post("/api/chat", json={"chat_id": "chat-1", "message": "hi"}, headers={"Authorization": "Bearer bad"}).status_code == 401
    assert client.get("/api/tickets").status_code == 401
    assert client.get("/api/tickets", headers={"Authorization": "Bearer bad"}).status_code == 401
    assert client.post("/api/logout").status_code == 401
    assert client.post("/api/logout", headers={"Authorization": "Bearer bad"}).status_code == 401

    preflight = client.options(
        "/api/login",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code in (200, 204)
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:3000"

    disallowed = client.options(
        "/api/login",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert disallowed.headers.get("access-control-allow-origin") != "http://evil.example"


class BrokenSearch:
    def search(self, query: str):
        raise RuntimeError('Pinecone down')


class BrokenDesk(StubDeskWithCreate):
    def create(self, **kwargs):
        # still create ticket record for fallback path
        return super().create(**kwargs)


def test_A11a_tool_failure_returns_apology_no_crash(tmp_path: Path) -> None:
    """A11-a: tool/help failure returns apology + ticket offer; no crash/leak."""
    client = _make_client(
        tmp_path,
        search=BrokenSearch(),
        desk=BrokenDesk(),
        responses=[
            AIMessage(content='', tool_calls=[{'name': 'search_help', 'args': {'query': 'What payment methods do you accept?'}, 'id': 's1'}]),
            AIMessage(content='dummy'),
        ],
    )
    login = client.post('/api/login', json={'customer_id': 'C-105', 'last4': '9011'})
    assert login.status_code == 200
    token = login.json()['token']
    headers = {'Authorization': f'Bearer {token}'}

    r = client.post('/api/chat', json={'chat_id': 'chat-1', 'message': 'What payment methods do you accept?'}, headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body['chat_id'] == 'chat-1'
    reply = body['reply'].lower()
    assert 'sorry' in reply or 'apolog' in reply
    assert 'ticket' in reply
    assert 'traceback' not in reply
    assert 'pinecone down' not in reply
    assert isinstance(body['sources'], list)
    # ticket offered/created
    assert body['ticket'] is None or (isinstance(body['ticket'], dict) and 'ticket_id' in body['ticket'])


def test_A12a_customer_logs_have_customer_id_and_no_tokens(tmp_path: Path) -> None:
    """A12-a: customer log lines include customer_id and never contain session tokens/keys."""
    log_path = tmp_path / 'copilot.jsonl'
    desk = StubDeskWithCreate()
    search = StubSearchResult({
        'found': True,
        'results': [{'text': 'Cash on delivery is accepted.', 'source': 'Payment methods › Cash on delivery', 'file': '06-payment-methods.md', 'score': 0.9}],
        'error': None,
    })
    client = _make_client(
        tmp_path,
        desk=desk,
        search=search,
        responses=[
            AIMessage(content='', tool_calls=[{'name': 'search_help', 'args': {'query': 'Do you take cash?'}, 'id': 's1'}]),
            AIMessage(content='', tool_calls=[{'name': 'create_ticket', 'args': {'summary': 'Need help', 'reason': 'not_found', 'order_id': None}, 'id': 't1'}]),
            AIMessage(content='Ticket T-0001 is open. Our team replies within 24 hours.'),
        ],
    )
    login = client.post('/api/login', json={'customer_id': 'C-105', 'last4': '9011'})
    assert login.status_code == 200
    token = login.json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    r = client.post('/api/chat', json={'chat_id': 'chat-1', 'message': 'Do you take cash?'}, headers=headers)
    assert r.status_code == 200

    lines = [json.loads(line) for line in log_path.read_text(encoding='utf-8').splitlines() if line.strip()]
    assert lines
    # every line should be JSON object with expected base keys
    for row in lines:
        assert isinstance(row, dict)
        assert 'time' in row and 'level' in row and 'event' in row

    customer_events = [row for row in lines if row.get('event') in {'login', 'message_in', 'message_out', 'ticket_created', 'escalated', 'error', 'tool_call'}]
    assert customer_events
    for row in customer_events:
        assert row.get('customer_id') == 'C-105'

    raw = log_path.read_text(encoding='utf-8')
    assert token not in raw
    assert 'Bearer' not in raw
    assert 'PINECONE_API_KEY' not in raw
    assert 'GROQ_API_KEY' not in raw
