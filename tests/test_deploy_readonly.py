"""Read-only serverless filesystem tests for hosted (Vercel) deployments."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from copilot.api import create_app
from copilot.db import InMemoryRepository
from copilot.logs import log_event
from tests.fakes import FakeChatModel

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CUSTOMERS_PATH = str(DATA_DIR / "customers.json")


def test_DEPLOY1_log_event_survives_readonly_log_path(tmp_path: Path) -> None:
    """DEPLOY1: an unwritable log target (read-only FS) never breaks a request."""
    blocked = tmp_path / "readonly.jsonl"
    blocked.mkdir()  # opening a directory for append raises OSError on every OS
    record = log_event(blocked, "login", level="INFO", customer_id="C-101", ok=True)
    assert record["event"] == "login"
    assert record["customer_id"] == "C-101"


def test_DEPLOY2_customer_login_succeeds_with_readonly_log_path(tmp_path: Path) -> None:
    """DEPLOY2: customer login returns 200 even when the configured log path is read-only."""
    blocked = tmp_path / "readonly.jsonl"
    blocked.mkdir()
    app = create_app(
        model=FakeChatModel(responses=[AIMessage(content="Hello from QuickBasket.")]),
        data_dir=str(DATA_DIR),
        log_path=str(blocked),
        repository=InMemoryRepository(),
        customers=CUSTOMERS_PATH,
    )
    client = TestClient(app)
    customers = json.loads(Path(CUSTOMERS_PATH).read_text(encoding="utf-8"))
    first = customers[0]
    first_id = first["customer_id"]
    last4 = str(first.get("phone", ""))[-4:]
    response = client.post(
        "/api/login", json={"customer_id": first_id, "last4": last4}
    )
    assert response.status_code == 200
    assert response.json()["customer_id"] == first_id
    assert response.json()["token"]
