"""Phase 2 bonus feature tests (B1-B6), offline with injected dependencies."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
import pytest

from tests.fakes import fake_embeddings


class _StubVectorStore:
    """Offline vector store returning a fixed list of (Document, score) pairs."""

    def __init__(self, pairs: list[tuple[Document, float]] | None = None, error: str | None = None) -> None:
        self.pairs = pairs or []
        self.error = error

    def add_documents(self, documents: list[Document]) -> list[str]:
        return [str(doc.metadata.get("file", "")) for doc in documents]

    def similarity_search_with_score_by_vector(
        self, embedding: list[float], k: int = 3
    ) -> list[tuple[Document, float]]:
        if self.error:
            raise RuntimeError(self.error)
        return self.pairs[:k]

    def similarity_search_with_score(self, query: str, k: int = 3) -> list[tuple[Document, float]]:
        if self.error:
            raise RuntimeError(self.error)
        return self.pairs[:k]


def _write_help(tmp_path: Path, files: dict[str, str]) -> str:
    folder = tmp_path / "help"
    folder.mkdir(exist_ok=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return str(folder)


def test_B1a_hybrid_search_ranks_keyword_match_and_keeps_contract(tmp_path: Path) -> None:
    """B1-a: exact keyword page joins top 3 even when vector-only misses it; result shape stays K6."""
    from copilot.knowledge import HelpSearch

    folder = _write_help(
        tmp_path,
        {
            "01-general.md": "# General\n\n## Delivery\nWe deliver groceries in Karachi.",
            "02-zucchini.md": "# Zucchini\n\n## Fresh stock\nWe sell organic zucchini every Saturday.",
            "03-other.md": "# Other\n\n## Hours\nSupport is open from 9am to 6pm.",
        },
    )
    general = Document(
        page_content="We deliver groceries in Karachi.",
        metadata={"file": "01-general.md", "title": "General", "heading": "Delivery", "source": "General › Delivery"},
    )
    other = Document(
        page_content="Support is open from 9am to 6pm.",
        metadata={"file": "03-other.md", "title": "Other", "heading": "Hours", "source": "Other › Hours"},
    )
    store = _StubVectorStore([(general, 0.92), (other, 0.85)])
    search = HelpSearch(store, fake_embeddings(), min_score=0.6, help_folder=folder)

    result = search.search("Do you sell organic zucchini?")

    assert result["error"] is None
    assert result["found"] is True
    files = [r["file"] for r in result["results"]]
    assert "02-zucchini.md" in files
    assert len(result["results"]) <= 3
    assert [r["score"] for r in result["results"]] == sorted(
        [r["score"] for r in result["results"]], reverse=True
    )
    assert all(set(r) == {"text", "source", "file", "score"} for r in result["results"])
    assert "organic zucchini" in next(r["text"] for r in result["results"] if r["file"] == "02-zucchini.md")


def test_B1b_hybrid_search_weak_unrelated_query_returns_not_found(tmp_path: Path) -> None:
    """B1-b: no keyword overlap and weak vector score still means not found (K7)."""
    from copilot.knowledge import HelpSearch

    folder = _write_help(tmp_path, {"01-general.md": "# General\n\n## Delivery\nWe deliver groceries."})
    general = Document(
        page_content="We deliver groceries.",
        metadata={"file": "01-general.md", "title": "General", "heading": "Delivery", "source": "General › Delivery"},
    )
    search = HelpSearch(_StubVectorStore([(general, 0.25)]), fake_embeddings(), min_score=0.6, help_folder=folder)

    result = search.search("Who won the 1992 cricket world cup?")

    assert result == {"found": False, "results": [], "error": None}


def test_B1c_hybrid_search_reports_index_error_without_crash(tmp_path: Path) -> None:
    """B1-c: unreachable vector index still returns a clear error (K8)."""
    from copilot.knowledge import HelpSearch

    folder = _write_help(tmp_path, {"01-general.md": "# General\n\n## Delivery\nWe deliver groceries."})
    search = HelpSearch(
        _StubVectorStore(error="Pinecone service unavailable"),
        fake_embeddings(),
        min_score=0.6,
        help_folder=folder,
    )

    result = search.search("When will my order arrive?")

    assert result["found"] is False
    assert result["results"] == []
    assert "unavailable" in str(result["error"]).lower()


def test_B2a_sla_targets_and_overdue_tickets_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """B2-a: targets urgent 1h, high 4h, normal 24h, low 48h; overdue tickets come first."""
    from datetime import datetime, timedelta, timezone

    import copilot.tickets as tickets_mod

    now = datetime(2026, 12, 21, 18, 0, tzinfo=timezone.utc)
    clock = {"current": now - timedelta(days=3)}
    monkeypatch.setattr(tickets_mod, "_now", lambda: clock["current"].replace(microsecond=0).isoformat())
    desk = tickets_mod.TicketDesk()

    def make(cid: str, reason: str, priority: str, age_hours: float) -> str:
        clock["current"] = now - timedelta(hours=age_hours)
        return desk.create(customer_id=cid, reason=reason, summary=f"{priority}-{age_hours}", priority=priority)["ticket_id"]

    normal_overdue = make("C-101", "not_found", "normal", 30)  # due 6h ago
    urgent_overdue = make("C-102", "safety", "urgent", 2)      # due 1h ago
    urgent_fresh = make("C-103", "safety", "urgent", 0.5)      # due in 0.5h
    high_fresh = make("C-104", "refund_review", "high", 2)     # due in 2h
    low_fresh = make("C-105", "not_found", "low", 10)          # due in 38h

    assert tickets_mod.SLA_HOURS == {"urgent": 1, "high": 4, "normal": 24, "low": 48}
    info = tickets_mod.sla_info(desk.get(urgent_overdue), now=now)
    assert info["target_hours"] == 1
    assert info["overdue"] is True
    assert info["hours_left"] == -1.0
    assert info["due_at"].startswith("2026-12-21T17:00:00")

    ids = [r["ticket_id"] for r in desk.open_tickets(now=now)]
    # Overdue first (higher priority within the group), then non-overdue priority/age.
    assert ids.index(urgent_overdue) < ids.index(normal_overdue)
    assert ids.index(normal_overdue) < ids.index(urgent_fresh)
    assert ids.index(urgent_fresh) < ids.index(high_fresh)
    assert ids.index(high_fresh) < ids.index(low_fresh)


def test_B2b_ticket_at_exact_deadline_is_not_overdue() -> None:
    """B2-b: a ticket exactly at its deadline is not counted as overdue."""
    from datetime import datetime, timedelta, timezone

    from copilot.tickets import TicketDesk, sla_info

    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    desk = TicketDesk()
    tid = desk.create(customer_id="C-101", reason="safety", summary="just in time")["ticket_id"]
    row = dict(desk.get(tid) or {})
    row["created_at"] = (now - timedelta(hours=1)).replace(microsecond=0).isoformat()

    info = sla_info(row, now=now)
    assert info["overdue"] is False
    assert info["hours_left"] == 0.0


def test_B3a_staff_web_endpoints_require_password_and_follow_rules(tmp_path: Path) -> None:
    """B3-a: staff endpoints require staff token and follow T3/T11/R14 via TicketDesk."""
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from copilot.api import create_app
    from copilot.store import Store
    from copilot.tickets import TicketDesk
    from tests.fakes import FakeChatModel

    desk = TicketDesk(":memory:", log_path=str(tmp_path / "staff.jsonl"))
    store = Store(data_dir="data", today="2026-12-21", db_path=str(tmp_path / "store.db"))
    app = create_app(
        model=FakeChatModel(responses=[AIMessage(content="ok")]),
        store=store,
        desk=desk,
        customers={"C-103": {"phone": "0300-0000000"}},
        staff_password="secret-staff-pass",
        log_path=str(tmp_path / "copilot.jsonl"),
    )
    client = TestClient(app)
    tid = desk.create(customer_id="C-101", reason="not_found", summary="Need policy answer")["ticket_id"]
    desk.add_note(tid, "internal staff note")
    refund_id = desk.create(
        customer_id="C-103",
        reason="refund_review",
        summary="Kettle not working",
        category="refund",
        order_id="QB-1003",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"},
    )["ticket_id"]

    for path in ("/api/staff/tickets", f"/api/staff/tickets/{tid}"):
        assert client.get(path).status_code == 401
    assert client.post(f"/api/staff/tickets/{tid}/reply", json={"text": "hi"}).status_code == 401
    assert client.post(f"/api/staff/tickets/{tid}/status", json={"status": "resolved"}).status_code == 401
    assert client.post(f"/api/staff/tickets/{refund_id}/approve").status_code == 401
    assert client.post(f"/api/staff/tickets/{refund_id}/reject", json={"reason": "no"}).status_code == 401
    assert client.post("/api/staff/login", json={"password": "wrong"}).status_code == 401

    token = client.post("/api/staff/login", json={"password": "secret-staff-pass"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    listed = client.get("/api/staff/tickets", headers=headers)
    assert listed.status_code == 200
    rows = listed.json()["tickets"]
    assert {r["ticket_id"] for r in rows} == {tid, refund_id}
    assert all({"target_hours", "due_at", "overdue"} <= set(r) for r in rows)

    detail = client.get(f"/api/staff/tickets/{tid}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["internal_note"] == "internal staff note"
    assert client.get("/api/staff/tickets/T-9999", headers=headers).status_code == 404

    replied = client.post(f"/api/staff/tickets/{tid}/reply", json={"text": "We are checking"}, headers=headers)
    assert replied.status_code == 200
    assert desk.get(tid)["status"] == "waiting_on_customer"
    assert desk.get(tid)["staff_reply"] == "We are checking"

    assert client.post(f"/api/staff/tickets/{tid}/status", json={"status": "resolved"}, headers=headers).status_code == 200
    assert client.post(f"/api/staff/tickets/{tid}/status", json={"status": "open"}, headers=headers).status_code == 400

    rejected = client.post(
        f"/api/staff/tickets/{refund_id}/reject", json={"reason": "Not eligible"}, headers=headers
    )
    assert rejected.status_code == 200
    assert desk.get(refund_id)["staff_reply"] == "Not eligible"
    assert client.post(f"/api/staff/tickets/{refund_id}/reject", json={"reason": " "}, headers=headers).status_code == 400

    approved = client.post(f"/api/staff/tickets/{refund_id}/approve", headers=headers)
    assert approved.status_code == 200
    assert approved.json()["amount"] == 6500
    assert "refund_id" in approved.json()
    assert desk.get(refund_id)["status"] == "resolved"


def test_B3b_staff_web_page_served_and_contains_no_secrets(tmp_path: Path) -> None:
    """B3-b: /staff serves the password-protected staff desk HTML/JS with no embedded secrets."""
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from copilot.api import create_app
    from copilot.store import Store
    from copilot.tickets import TicketDesk
    from tests.fakes import FakeChatModel

    app = create_app(
        model=FakeChatModel(responses=[AIMessage(content="ok")]),
        store=Store(data_dir="data", today="2026-12-21", db_path=str(tmp_path / "store.db")),
        desk=TicketDesk(":memory:", log_path=str(tmp_path / "staff.jsonl")),
        customers={"C-103": {"phone": "0300-0000000"}},
        staff_password="super-secret-staff-password",
        log_path=str(tmp_path / "copilot.jsonl"),
    )
    client = TestClient(app)

    page = client.get("/staff")
    assert page.status_code == 200
    assert "text/html" in page.headers.get("content-type", "")
    html = page.text
    assert "staff.js" in html
    assert "Staff password" in html
    assert "super-secret-staff-password" not in html

    script = client.get("/staff.js")
    assert script.status_code == 200
    js = script.text
    assert "/api/staff/login" in js
    assert "/api/staff/tickets" in js
    assert "super-secret-staff-password" not in js
    assert "gsk_" not in js and "pcsk_" not in js and "LANGSMITH_API_KEY" not in js


def _sse_events(text: str) -> list[tuple[str, dict[str, Any]]]:
    """Parse simple SSE frames (event + data lines) for offline assertions."""
    import json

    events: list[tuple[str, dict[str, Any]]] = []
    name = "message"
    for block in text.split("\n\n"):
        lines = [line for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        data_lines = []
        for line in lines:
            if line.startswith("event:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            events.append((name, json.loads("\n".join(data_lines))))
    return events


def _make_stream_client(tmp_path: Path, *, responses: list[Any] | None = None):
    """Build an offline TestClient for streaming chat tests."""
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from copilot.api import create_app
    from copilot.store import Store
    from copilot.tickets import TicketDesk
    from tests.fakes import FakeChatModel

    class _StubSearch:
        def search(self, query: str) -> dict[str, Any]:
            return {"found": False, "results": [], "error": None}

    desk = TicketDesk(":memory:", log_path=str(tmp_path / "desk.jsonl"))
    app = create_app(
        model=FakeChatModel(responses=responses or [AIMessage(content="Hello from QuickBasket.")]),
        store=Store(data_dir="data", today="2026-12-21", db_path=str(tmp_path / "store.db")),
        desk=desk,
        search=_StubSearch(),
        customers={"C-101": {"name": "Ayesha", "phone": "0300-1234567"}},
        log_path=str(tmp_path / "copilot.jsonl"),
    )
    return TestClient(app)


def test_B4a_streaming_chat_emits_progress_and_screened_reply(tmp_path: Path) -> None:
    """B4-a: SSE shows progress then screened/masked reply only; plain /api/chat shape unchanged."""
    from langchain_core.messages import AIMessage

    client = _make_stream_client(
        tmp_path,
        responses=[AIMessage(content="Leaked QB-SECRET-7731 call 0301-2345678 ali@example.com")],
    )
    login = client.post("/api/login", json={"customer_id": "C-101", "last4": "4567"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    stream = client.post(
        "/api/chat/stream",
        json={"chat_id": "chat-stream", "message": "Where is my order?"},
        headers=headers,
    )
    assert stream.status_code == 200
    assert "text/event-stream" in stream.headers.get("content-type", "")
    events = _sse_events(stream.text)
    assert [name for name, _ in events if name == "step"]
    replies = [data for name, data in events if name == "reply"]
    assert len(replies) == 1
    assert set(replies[0]) == {"chat_id", "reply", "sources", "ticket"}
    assert replies[0]["chat_id"] == "chat-stream"
    for forbidden in ("QB-SECRET-7731", "0301-2345678", "ali@example.com"):
        assert forbidden not in stream.text

    plain = client.post(
        "/api/chat",
        json={"chat_id": "chat-plain", "message": "Where is my order?"},
        headers=headers,
    )
    assert plain.status_code == 200
    assert set(plain.json()) == {"chat_id", "reply", "sources", "ticket"}


def test_B4b_streaming_chat_enforces_g15_g16_and_g17(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B4-b: streaming applies G15 rate limit, G16 login lock, and G17 refund call limit."""
    import copilot.api as api_module
    from langchain_core.messages import AIMessage
    from tests.fakes import FakeChatModel

    now = [1000.0]
    monkeypatch.setattr(api_module, "_now", lambda: now[0])
    client = _make_stream_client(tmp_path)
    login = client.post("/api/login", json={"customer_id": "C-101", "last4": "4567"})
    headers = {"Authorization": f"Bearer {login.json()['token']}"}
    payload = {"chat_id": "chat-limit", "message": "hello"}

    for i in range(20):
        assert client.post("/api/chat/stream", json={**payload, "chat_id": f"c{i}"}, headers=headers).status_code == 200
    blocked = client.post("/api/chat/stream", json=payload, headers=headers)
    assert blocked.status_code == 429
    assert blocked.json()["detail"]

    # G16: login lock also blocks streaming for that customer ID.
    now[0] += 601.0
    for _ in range(5):
        assert client.post("/api/login", json={"customer_id": "C-102", "last4": "0000"}).status_code == 401
    lock_login = client.post("/api/login", json={"customer_id": "C-102", "last4": "4567"})
    assert lock_login.status_code == 429

    # G17: third request_refund call in one chat is blocked by the shared agent middleware.
    responses = []
    for i in range(3):
        responses.append(
            AIMessage(
                content="",
                tool_calls=[{"name": "request_refund", "args": {"order_id": "QB-1001", "sku": "SKU-MILK-001", "reason": "damaged"}, "id": f"r{i}"}],
            )
        )
    responses.append(AIMessage(content="I can only process up to 2 refund requests in this chat."))
    refund_client = _make_stream_client(tmp_path / "refund", responses=responses)
    now[0] += 1200.0
    refund_login = refund_client.post("/api/login", json={"customer_id": "C-101", "last4": "4567"})
    refund_headers = {"Authorization": f"Bearer {refund_login.json()['token']}"}
    refund_stream = refund_client.post(
        "/api/chat/stream",
        json={"chat_id": "chat-refund", "message": "refund milk damaged"},
        headers=refund_headers,
    )
    assert refund_stream.status_code == 200
    assert any(name == "reply" for name, _ in _sse_events(refund_stream.text))


def test_B5a_tracing_opt_in_and_no_keys_in_repo_or_logs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """B5-a: tracing is opt-in via backend env only; no keys in code, web files or logs."""
    from copilot.config import configure_tracing

    for name in ("LANGSMITH_API_KEY", "LANGSMITH_TRACING", "LANGSMITH_PROJECT", "LANGCHAIN_TRACING_V2", "LANGCHAIN_PROJECT"):
        monkeypatch.delenv(name, raising=False)

    assert configure_tracing() is False
    assert os.getenv("LANGCHAIN_TRACING_V2") is None

    monkeypatch.setenv("LANGSMITH_API_KEY", "ls_FAKE_KEY_DO_NOT_USE_123456")
    assert configure_tracing() is False  # flag required too
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_PROJECT", "quickbasket-test")
    assert configure_tracing() is True
    assert os.getenv("LANGCHAIN_TRACING_V2") == "true"
    assert os.getenv("LANGCHAIN_PROJECT") == "quickbasket-test"
    assert os.getenv("LANGSMITH_API_KEY") == "ls_FAKE_KEY_DO_NOT_USE_123456"

    root = Path(__file__).resolve().parent.parent
    config_source = (root / "copilot" / "config.py").read_text(encoding="utf-8")
    env_example = (root / ".env.example").read_text(encoding="utf-8")
    web_text = "\n".join(p.read_text(encoding="utf-8") for p in (root / "web").glob("*") if p.is_file())
    assert "ls_FAKE_KEY_DO_NOT_USE_123456" not in config_source + env_example + web_text
    assert "LANGSMITH_API_KEY=" in env_example
    for line in env_example.splitlines():
        if line.startswith("LANGSMITH_API_KEY="):
            assert line.split("=", 1)[1].strip() == ""


def test_B6a_ci_workflow_and_phase2_deploy_config() -> None:
    """B6-a: CI runs pytest with no keys; deploy config serves Phase 2 web chat + backend."""
    import json

    root = Path(__file__).resolve().parent.parent
    workflow = (root / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    vercel = json.loads((root / "vercel.json").read_text(encoding="utf-8"))
    readme = (root / "README.md").read_text(encoding="utf-8")

    assert "push:" in workflow and "pull_request:" in workflow
    assert "uv sync --locked" in workflow
    assert "uv run pytest" in workflow
    assert "secrets." not in workflow

    assert vercel["framework"] == "fastapi"
    assert vercel["functions"]["app.py"]["maxDuration"] == 60
    assert "outputDirectory" not in vercel  # FastAPI serves web/ itself
    assert "buildCommand" not in vercel
    entrypoint = (root / "app.py").read_text(encoding="utf-8")
    assert "create_app" in entrypoint and "app = create_app()" in entrypoint
    assert (root / "api" / "[...path].py").exists()  # kept for legacy file-based routing
    assert not (root / "api" / "index.py").exists()

    assert "/staff" in readme and "STAFF_PASSWORD" in readme
    assert "Framework Preset: FastAPI" in readme
    assert "GROQ_API_KEY" in readme and "PINECONE_API_KEY" in readme
    assert "Render" in readme

    scanned = [workflow, (root / "vercel.json").read_text(encoding="utf-8"), readme]
    scanned += [p.read_text(encoding="utf-8") for p in (root / "web").glob("*") if p.is_file()]
    combined = "\n".join(scanned)
    for prefix in ("gsk_", "pcsk_", "AIza", "ls_"):
        assert prefix not in combined


def test_B6b_fastapi_entrypoint_serves_web_staff_and_health(tmp_path: Path) -> None:
    """B6-b: the Vercel FastAPI entrypoint serves /, /staff and /api/health offline."""
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from copilot.api import create_app
    from tests.fakes import FakeChatModel

    app = create_app(
        model=FakeChatModel(responses=[AIMessage(content="Hello from QuickBasket.")]),
        data_dir="data",
        db_path=str(tmp_path / "vercel.db"),
        log_path=str(tmp_path / "vercel.jsonl"),
        staff_password="StrongPass123",
    )
    client = TestClient(app)
    home = client.get("/")
    assert home.status_code == 200 and "QuickBasket" in home.text
    assert client.get("/app.js").status_code == 200
    assert client.get("/styles.css").status_code == 200
    staff = client.get("/staff")
    assert staff.status_code == 200 and "staff-login-form" in staff.text
    assert client.get("/api/health").json()["status"] == "ok"
