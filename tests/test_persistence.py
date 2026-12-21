"""Persistence tests for the web portals (fake model + offline repository only)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from copilot.api import create_app
from copilot.db import InMemoryRepository, get_repository
from copilot.runtime import Runtime
from copilot.store import Store
from tests.fakes import FakeChatModel

DATA_DIR = str(Path(__file__).resolve().parent.parent / "data")
STAFF_PASSWORD = "test-staff-pass"


def _refund_responses() -> list[AIMessage]:
    return [
        AIMessage(
            content="",
            tool_calls=[{
                "name": "issue_refund",
                "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
                "id": "call_issue",
            }],
        ),
        AIMessage(content="Refund RF-0001 issued for QB-1001 (F-102)."),
    ]


def _runtime(
    repo: InMemoryRepository,
    responses: list[AIMessage],
    tmp_path: Path,
) -> Runtime:
    return Runtime(
        model=FakeChatModel(responses=responses),
        data_dir=DATA_DIR,
        log_path=str(tmp_path / "log.jsonl"),
        today="2026-12-21",
        repository=repo,
    )


def test_NP1a_no_database_keeps_offline_behavior(tmp_path: Path) -> None:
    """NP1-a: without a repository, chat still works and stays offline."""
    fake = FakeChatModel(responses=[AIMessage(content="Hello from QuickBasket.")])
    runtime = Runtime(
        model=fake,
        data_dir=DATA_DIR,
        log_path=str(tmp_path / "log.jsonl"),
        today="2026-12-21",
    )
    result = runtime.start_chat("Where is my order QB-1005?")
    assert result["reply"] == "Hello from QuickBasket."
    assert result["pending_approval"] is None


def test_NP1b_database_url_selects_neon_repository(
    tmp_path: Path, monkeypatch: object
) -> None:
    """NP1-b: a configured database URL selects the persistent repository."""
    sentinel = object()
    monkeypatch.setenv("DATABASE_URL", "postgresql://placeholder")
    monkeypatch.setattr("copilot.db.NeonRepository", lambda url: sentinel)

    assert get_repository() is sentinel


def test_NP1c_injected_repository_reaches_api(tmp_path: Path) -> None:
    """NP1-b: the API accepts a repository and exposes it on app state."""
    repo = InMemoryRepository()
    app = create_app(
        model=FakeChatModel(responses=[AIMessage(content="Hello.")]),
        data_dir=DATA_DIR,
        log_path=str(tmp_path / "log.jsonl"),
        today="2026-12-21",
        staff_password=STAFF_PASSWORD,
        repository=repo,
    )
    assert app.state.repository is repo
    assert TestClient(app).get("/api/health").status_code == 200


def test_NP2a_pending_approval_survives_restart(tmp_path: Path) -> None:
    """NP2-a: a restart does not lose the pending refund approval details."""
    repo = InMemoryRepository()
    first = _runtime(repo, _refund_responses(), tmp_path)
    started = first.start_chat("Refund damaged F-102 from QB-1001")
    assert started["pending_approval"] is not None

    restarted = _runtime(repo, [AIMessage(content="Continuing.")], tmp_path)
    items = restarted.list_pending_approvals()
    assert any(
        i["order_id"] == "QB-1001"
        and i["sku"] == "F-102"
        and i["amount"] > 0
        for i in items
    )


def test_NP2b_records_survive_restart(tmp_path: Path) -> None:
    """NP2-b: tickets and refunds recorded earlier are visible after a restart."""
    repo = InMemoryRepository()
    store = Store(data_dir=DATA_DIR, today="2026-12-21")
    assert store.create_ticket(
        "Late delivery complaint", "delivery_problem", "normal", "QB-1005"
    )["ok"]
    assert store.issue_refund("QB-1001", "F-102", "damaged")["ok"]
    repo.sync_tickets(store.list_tickets())
    repo.sync_refunds(store.list_refunds())

    restarted = _runtime(repo, [AIMessage(content="Hello.")], tmp_path)
    assert any(t["ticket_id"] == "T-0001" for t in restarted.store.list_tickets())
    assert any(r["refund_id"] == "RF-0001" for r in restarted.store.list_refunds())


def test_NP3a_resume_after_restart_records_refund(tmp_path: Path) -> None:
    """NP3-a: staff can resume a pending approval after the backend restarted."""
    repo = InMemoryRepository()
    first = _runtime(repo, _refund_responses(), tmp_path)
    started = first.start_chat("Refund damaged F-102 from QB-1001")
    thread_id = started["thread_id"]

    restarted = _runtime(
        repo, [AIMessage(content="Refund RF-0001 approved by staff.")], tmp_path
    )
    result = restarted.resume_chat(thread_id, True, "Approved by staff")

    assert result["pending_approval"] is None
    assert "refund" in result["reply"].lower()
    assert repo.get_pending_approval(thread_id) is None
    assert any(
        r["order_id"] == "QB-1001" and r["sku"] == "F-102"
        for r in restarted.store.list_refunds()
    )


def test_NP4a_checkpoint_state_survives_restart(tmp_path: Path) -> None:
    """NP4-a: a new runtime continues an existing thread with its history."""
    repo = InMemoryRepository()
    first = _runtime(repo, [AIMessage(content="First answer.")], tmp_path)
    started = first.start_chat("Where is my order QB-1005?")
    thread_id = started["thread_id"]

    restarted = _runtime(repo, [AIMessage(content="Second answer.")], tmp_path)
    result = restarted.start_chat("And delivery timing?", thread_id)

    assert result["reply"] == "Second answer."
    convo = repo.get_conversation(thread_id)
    assert convo is not None
    assert len(convo["messages"]) >= 4
