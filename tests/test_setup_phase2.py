"""Setup tests for Phase 2 P1-P7 (offline, no network or real keys)."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.vectorstores import InMemoryVectorStore

from copilot.config import ConfigError, get_embeddings, get_vector_client
from tests.fakes import fake_embeddings, memory_vector_store


def test_P3_get_embeddings_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_embeddings uses Gemini settings without setting task_type (offline)."""
    monkeypatch.setattr("copilot.config.load_dotenv", lambda: None)
    monkeypatch.setenv("GOOGLE_API_KEY", "fake-gemini-key")
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")

    captured: dict[str, Any] = {}

    class StubEmbeddings:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

    monkeypatch.setattr("copilot.config.GoogleGenerativeAIEmbeddings", StubEmbeddings)
    embeddings = get_embeddings()

    assert isinstance(embeddings, StubEmbeddings)
    assert captured == {
        "model": "gemini-embedding-001",
        "output_dimensionality": 768,
        "google_api_key": "fake-gemini-key",
    }
    assert "task_type" not in captured

    monkeypatch.setenv("GOOGLE_API_KEY", "")
    with pytest.raises(ConfigError, match="GOOGLE_API_KEY"):
        get_embeddings()


def test_P3_get_vector_client_pinecone(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_vector_client uses the Pinecone API key from settings."""
    monkeypatch.setattr("copilot.config.load_dotenv", lambda: None)
    monkeypatch.setenv("PINECONE_API_KEY", "fake-pinecone-key")

    captured: dict[str, Any] = {}

    class StubPinecone:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

    monkeypatch.setattr("copilot.config.Pinecone", StubPinecone)
    get_vector_client()

    assert captured == {"api_key": "fake-pinecone-key"}

    monkeypatch.setenv("PINECONE_API_KEY", "")
    with pytest.raises(ConfigError, match="PINECONE_API_KEY"):
        get_vector_client()


def test_P4_fakes_offline() -> None:
    """The new fakes provide deterministic embeddings and an in-memory vector store."""
    embeddings = fake_embeddings()
    assert isinstance(embeddings, DeterministicFakeEmbedding)
    assert len(embeddings.embed_query("Fresh items")) == 64
    assert embeddings.embed_query("Fresh items") == embeddings.embed_query("Fresh items")
    assert embeddings.embed_query("Fresh items") != embeddings.embed_query("Delivery")

    store = memory_vector_store()
    assert isinstance(store, InMemoryVectorStore)
    store.add_texts(["Fresh items"], metadatas=[{"text": "Fresh items"}])
    hits = store.similarity_search_with_score("Fresh items", k=1)
    assert hits[0][0].metadata == {"text": "Fresh items"}
    assert hits[0][1] > 0.99
