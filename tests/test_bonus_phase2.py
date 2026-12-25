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
