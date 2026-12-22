"""Feature 4 tests (K1-K8), offline. One test per acceptance criterion."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
import pytest

from tests.fakes import fake_embeddings, memory_vector_store

ROOT = Path(__file__).resolve().parent.parent
HELP_FOLDER = ROOT / "data" / "help"


class CountingEmbeddings:
    """Deterministic embeddings wrapper that counts calls (offline, no network)."""

    def __init__(self, size: int = 64) -> None:
        self._inner = DeterministicFakeEmbedding(size=size)
        self.embed_documents_calls = 0
        self.embed_query_calls = 0

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.embed_documents_calls += 1
        return self._inner.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        self.embed_query_calls += 1
        return self._inner.embed_query(text)


LIMESCALE_TEXT = (
    "Karachi's water leaves white limescale. Once a month, boil half water and half white "
    "vinegar, leave it for an hour, then rinse well."
)


class ScriptedSearchEmbeddings:
    """Offline deterministic embeddings that emulate a semantic hit for the kettle question."""

    def __init__(self, size: int = 64) -> None:
        self._inner = DeterministicFakeEmbedding(size=size)
        self.embed_documents_calls = 0
        self.embed_query_calls = 0

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.embed_documents_calls += 1
        return self._inner.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        self.embed_query_calls += 1
        # Emulate the configured embedding model matching the limescale question to its chunk.
        if "limescale" in text.lower() and "kettle" in text.lower():
            return self._inner.embed_query(LIMESCALE_TEXT)
        return self._inner.embed_query(text)


class BrokenVectorStore:
    """Vector store stub that fails on search (offline, no network)."""

    def similarity_search_with_score(self, query: str, k: int = 3) -> list[tuple[Document, float]]:
        raise RuntimeError("Pinecone service unavailable")

    def similarity_search_with_score_by_vector(
        self, embedding: list[float], k: int = 3
    ) -> list[tuple[Document, float]]:
        raise RuntimeError("Pinecone service unavailable")


class StubIndex:
    """Minimal Pinecone-like index stub that records operations."""

    def __init__(self, name: str = "") -> None:
        self.name = name
        self.upserts: list[dict[str, Any]] = []
        self.deletes: list[dict[str, Any]] = []

    def upsert(self, vectors: Any = None, namespace: str = "", **kwargs: Any) -> dict[str, Any]:
        self.upserts.append({"vectors": vectors, "namespace": namespace, **kwargs})
        count = len(vectors) if isinstance(vectors, list) else 0
        return {"upserted_count": count}

    def delete(self, delete_all: bool = False, namespace: str = "", **kwargs: Any) -> dict[str, Any]:
        self.deletes.append({"delete_all": delete_all, "namespace": namespace, **kwargs})
        return {}

    def describe_index_stats(self) -> dict[str, Any]:
        return {"total_vector_count": 0, "namespaces": {}}


class StubPineconeClient:
    """Pinecone client stub that records which index/collection name was used."""

    def __init__(self) -> None:
        self.index_names: list[str] = []
        self.indexes: dict[str, StubIndex] = {}

    def Index(self, name: str) -> StubIndex:  # noqa: N802 - Pinecone SDK name
        self.index_names.append(name)
        self.indexes.setdefault(name, StubIndex(name=name))
        return self.indexes[name]

    def index(self, name: str) -> StubIndex:
        return self.Index(name)


def test_K1a_load_help_pages_reads_only_help_folder() -> None:
    """K1-a: only data/help Markdown pages load, with real file and title metadata."""
    from copilot.knowledge import load_help_pages

    pages = load_help_pages(str(HELP_FOLDER))
    expected_files = {p.name for p in HELP_FOLDER.glob("*.md")}

    assert len(pages) == len(expected_files) == 20
    assert all(isinstance(page, Document) for page in pages)
    assert {page.metadata["file"] for page in pages} == expected_files

    refund = next(p for p in pages if p.metadata["file"] == "07-refund-policy.md")
    assert refund.metadata["title"] == "Refund policy"
    assert "## Who can get a refund" in refund.page_content
    assert "Only delivered orders can get a refund" in refund.page_content
    assert "policies.md" not in {p.metadata["file"] for p in pages}


def test_K2a_split_pages_keeps_metadata_and_source() -> None:
    """K2-a: chunks keep file, title, heading, and 'Title › Heading' source."""
    from copilot.knowledge import load_help_pages, split_pages

    pages = load_help_pages(str(HELP_FOLDER))
    chunks = split_pages(pages, max_chars=800)

    matches = [
        c
        for c in chunks
        if c.metadata.get("file") == "07-refund-policy.md"
        and c.metadata.get("heading") == "Reasons we accept"
    ]
    assert len(matches) >= 1
    for chunk in matches:
        assert chunk.metadata["title"] == "Refund policy"
        assert chunk.metadata["source"] == "Refund policy › Reasons we accept"

    assert any(
        "Damaged, wrong item, missing, expired, not working, and changed mind." in c.page_content
        for c in matches
    )


def test_K2b_long_section_splits_under_800_with_overlap() -> None:
    """K2-b: long sections split into <=800-char chunks with overlap and metadata."""
    from copilot.knowledge import split_pages

    long_body = " ".join(
        f"Sentence {i:03d} about fresh food quality and delivery in Karachi."
        for i in range(1, 61)
    )
    page = Document(
        page_content=f"# Fresh food quality\n\n## Keeping items fresh\n\n{long_body}",
        metadata={"file": "09-fresh-food-quality.md", "title": "Fresh food quality"},
    )

    chunks = split_pages([page], max_chars=800)
    assert len(chunks) >= 2
    assert all(len(c.page_content) <= 800 for c in chunks)
    for chunk in chunks:
        assert chunk.metadata["file"] == "09-fresh-food-quality.md"
        assert chunk.metadata["title"] == "Fresh food quality"
        assert chunk.metadata["heading"] == "Keeping items fresh"
        assert chunk.metadata["source"] == "Fresh food quality › Keeping items fresh"

    for first, second in zip(chunks, chunks[1:]):
        tail = first.page_content[-80:]
        assert any(tail[i : i + 20] in second.page_content for i in range(len(tail) - 19))


def test_K3a_search_uses_same_embedding_model_as_index() -> None:
    """K3-a: indexing and searching both use the passed embeddings object (no model created inside)."""
    from copilot.knowledge import HelpSearch, build_index

    embeddings = CountingEmbeddings(size=64)
    store = memory_vector_store()

    summary = build_index(store, embeddings, collection="quickbasket_help", folder=str(HELP_FOLDER))

    assert summary["pages"] == 20
    assert summary["chunks"] > 0
    assert embeddings.embed_documents_calls >= 1
    docs_calls = embeddings.embed_documents_calls
    query_calls = embeddings.embed_query_calls

    search = HelpSearch(store, embeddings, collection="quickbasket_help", min_score=0.0)
    result = search.search("Can I pay cash when my order arrives?")

    assert embeddings.embed_documents_calls == docs_calls
    assert embeddings.embed_query_calls == query_calls + 1
    assert result["found"] is True
    assert 1 <= len(result["results"]) <= 3


def test_K4a_build_index_uses_configured_pinecone_index() -> None:
    """K4-a: build_index stores into the configured Pinecone index name."""
    from copilot.knowledge import build_index

    client = StubPineconeClient()
    embeddings = fake_embeddings()

    summary = build_index(client, embeddings, collection="quickbasket_help", folder=str(HELP_FOLDER))

    assert summary["pages"] == 20
    assert summary["chunks"] > 0
    assert client.index_names
    assert all(name == "quickbasket_help" for name in client.index_names)
    index = client.indexes["quickbasket_help"]
    # Build should clear/recreate index content then upsert chunks.
    assert len(index.deletes) >= 1 or len(index.upserts) >= 1
    upserted = 0
    for call in index.upserts:
        vectors = call.get("vectors")
        if isinstance(vectors, list):
            upserted += len(vectors)
    assert upserted == summary["chunks"]


def test_K4b_build_index_uses_passed_collection_name() -> None:
    """K4-b: build_index uses the passed collection/index name, not a hardcoded one."""
    from copilot.knowledge import build_index

    client = StubPineconeClient()
    embeddings = fake_embeddings()

    summary = build_index(client, embeddings, collection="test_quickbasket_help", folder=str(HELP_FOLDER))

    assert summary["pages"] == 20
    assert summary["chunks"] > 0
    assert client.index_names
    assert all(name == "test_quickbasket_help" for name in client.index_names)
    assert "quickbasket_help" not in client.index_names


def test_K5a_rebuild_index_prints_pages_and_chunks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """K5-a: rebuild-index clears/recreates the index, stores all chunks, prints 20 pages."""
    import copilot.cli as cli
    from copilot.knowledge import load_help_pages, split_pages

    client = StubPineconeClient()
    monkeypatch.setattr(cli, "get_embeddings", fake_embeddings)
    monkeypatch.setattr(cli, "get_vector_client", lambda: client)
    monkeypatch.setenv("PINECONE_INDEX", "quickbasket_help")

    cli.main(["rebuild-index"])
    output = capsys.readouterr().out
    expected_chunks = len(split_pages(load_help_pages(str(HELP_FOLDER))))

    assert re.search(r"Pages:\s*20\b", output)
    assert re.search(r"Chunks:\s*" + str(expected_chunks) + r"\b", output)
    index = client.indexes.get("quickbasket_help")
    assert index is not None
    assert len(index.deletes) >= 1
    assert sum(len(c["vectors"]) for c in index.upserts) == expected_chunks


def test_K5b_rebuild_twice_has_no_duplicate_chunks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """K5-b: running rebuild twice prints identical counts with no duplicate chunks."""
    import copilot.cli as cli
    from copilot.knowledge import load_help_pages, split_pages

    client = StubPineconeClient()
    monkeypatch.setattr(cli, "get_embeddings", fake_embeddings)
    monkeypatch.setattr(cli, "get_vector_client", lambda: client)
    monkeypatch.setenv("PINECONE_INDEX", "quickbasket_help")

    cli.main(["rebuild-index"])
    first_output = capsys.readouterr().out
    index = client.indexes["quickbasket_help"]
    first_vectors = [v for call in index.upserts for v in call["vectors"]]

    cli.main(["rebuild-index"])
    second_output = capsys.readouterr().out
    second_vectors = [v for call in index.upserts for v in call["vectors"]][len(first_vectors) :]

    assert first_output == second_output
    assert re.search(r"Pages:\s*20\b", second_output)
    assert len(first_vectors) == len(second_vectors) == len(
        split_pages(load_help_pages(str(HELP_FOLDER)))
    )
    assert {v["id"] for v in first_vectors} == {v["id"] for v in second_vectors}
    assert len(index.deletes) >= 2


def test_K6a_search_returns_3_best_chunks_with_source_and_score() -> None:
    """K6-a: search returns at most 3 best chunks, best first, with text/source/file/score."""
    from copilot.knowledge import HelpSearch, build_index

    embeddings = ScriptedSearchEmbeddings()
    store = memory_vector_store()
    build_index(store, embeddings, collection="quickbasket_help", folder=str(HELP_FOLDER))
    docs_calls = embeddings.embed_documents_calls
    query_calls = embeddings.embed_query_calls

    search = HelpSearch(store, embeddings, collection="quickbasket_help", min_score=0.6)
    result = search.search("How do I clean limescale from my kettle?")

    assert embeddings.embed_documents_calls == docs_calls
    assert embeddings.embed_query_calls == query_calls + 1
    assert result["error"] is None
    assert result["found"] is True
    results = result["results"]
    assert 1 <= len(results) <= 3
    assert [r["score"] for r in results] == sorted([r["score"] for r in results], reverse=True)
    assert all(set(r) == {"text", "source", "file", "score"} for r in results)

    top = results[0]
    assert top["file"] == "12-kettle-care.md"
    assert top["source"] == "Electric kettle care › Removing limescale"
    assert "Karachi's water leaves white limescale" in top["text"]
    assert "boil half water and half white vinegar" in top["text"]
    assert isinstance(top["score"], float) and top["score"] >= 0.6


def test_K7a_weak_match_returns_not_found() -> None:
    """K7-a: unrelated query below the 0.6 cutoff returns not found with no weak chunks."""
    from copilot.knowledge import HelpSearch, build_index

    embeddings = fake_embeddings()
    store = memory_vector_store()
    build_index(store, embeddings, collection="quickbasket_help", folder=str(HELP_FOLDER))

    search = HelpSearch(store, embeddings, collection="quickbasket_help", min_score=0.6)
    result = search.search("Who won the cricket world cup in 1992?")

    assert result["found"] is False
    assert result["results"] == []
    assert result["error"] is None


def test_K8a_vector_store_error_returns_clear_error_no_crash() -> None:
    """K8-a: an unreachable vector store returns a clear error and never crashes."""
    from copilot.knowledge import HelpSearch

    broken = BrokenVectorStore()
    search = HelpSearch(broken, fake_embeddings(), collection="quickbasket_help", min_score=0.6)
    result = search.search("What payment methods do you accept?")

    assert result["found"] is False
    assert result["results"] == []
    assert isinstance(result["error"], str) and "unavailable" in result["error"].lower()
