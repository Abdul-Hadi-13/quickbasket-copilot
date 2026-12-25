"""Phase 2 bonus feature tests (B1-B6), offline with injected dependencies."""

from __future__ import annotations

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
