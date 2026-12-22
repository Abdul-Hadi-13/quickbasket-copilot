"""Setup tests for Phase 2 P1-P7 (offline, no network or real keys)."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from qdrant_client import QdrantClient, models

from copilot.config import ConfigError, get_embeddings, get_vector_client
from tests.fakes import fake_embeddings, memory_qdrant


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


def test_P3_get_vector_client_local_and_cloud(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_vector_client uses a local folder when QDRANT_URL is empty, else the cloud URL."""
    monkeypatch.setattr("copilot.config.load_dotenv", lambda: None)
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("QDRANT_PATH", "qdrant_data")
    monkeypatch.setenv("QDRANT_API_KEY", "")

    calls: list[dict[str, Any]] = []

    class StubQdrantClient:
        def __init__(self, **kwargs: Any) -> None:
            calls.append(kwargs)

    monkeypatch.setattr("copilot.config.QdrantClient", StubQdrantClient)

    get_vector_client()
    assert calls[-1] == {"path": "qdrant_data"}

    monkeypatch.setenv("QDRANT_URL", "https://example.cloud.qdrant.io:6333")
    monkeypatch.setenv("QDRANT_API_KEY", "fake-qdrant-key")
    get_vector_client()
    assert calls[-1] == {
        "url": "https://example.cloud.qdrant.io:6333",
        "api_key": "fake-qdrant-key",
    }


def test_P4_fakes_offline() -> None:
    """The new fakes provide deterministic embeddings and an in-memory Qdrant client."""
    embeddings = fake_embeddings()
    assert isinstance(embeddings, DeterministicFakeEmbedding)
    assert len(embeddings.embed_query("Fresh items")) == 64
    assert embeddings.embed_query("Fresh items") == embeddings.embed_query("Fresh items")
    assert embeddings.embed_query("Fresh items") != embeddings.embed_query("Delivery")

    client = memory_qdrant()
    assert isinstance(client, QdrantClient)
    client.create_collection(
        "offline_check",
        vectors_config=models.VectorParams(size=64, distance=models.Distance.COSINE),
    )
    client.upsert(
        "offline_check",
        points=[
            models.PointStruct(
                id=1,
                vector=embeddings.embed_query("Fresh items"),
                payload={"text": "Fresh items"},
            )
        ],
    )
    hits = client.query_points(
        "offline_check", query=embeddings.embed_query("Fresh items"), limit=3
    ).points
    assert hits[0].payload == {"text": "Fresh items"}
    assert hits[0].score > 0.99
