"""Help center loading, indexing, and search for the QuickBasket knowledge base (K1-K8)."""

from __future__ import annotations

import math
from pathlib import Path
import re
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

DEFAULT_HELP_FOLDER = "data/help"
DEFAULT_MAX_CHARS = 800
DEFAULT_COLLECTION = "quickbasket_help"
DEFAULT_MIN_SCORE = 0.6
DEFAULT_KEYWORD_WEIGHT = 0.65
_DEFAULT_HELP_DIR = Path(__file__).resolve().parent.parent / DEFAULT_HELP_FOLDER
_STOPWORDS = frozenset(
    {
        "a", "an", "the", "is", "are", "am", "be", "do", "does", "did", "i", "my",
        "we", "you", "your", "can", "could", "would", "what", "when", "where",
        "how", "why", "of", "to", "in", "for", "on", "at", "about", "and", "or",
        "with", "from", "ka", "ke", "ki", "hai", "hain", "kya", "main", "mera",
        "meri", "aap", "aapka", "aapki",
    }
)


def load_help_pages(folder: str = DEFAULT_HELP_FOLDER) -> list[Document]:
    """Load every Markdown help page from *folder* as a LangChain Document.

    Only ``.md`` files directly in *folder* are read (K1). Each document keeps
    its file name in ``metadata["file"]`` and its ``# `` title in
    ``metadata["title"]``. Args: folder: path to the help pages directory.
    """
    help_dir = Path(folder)
    pages: list[Document] = []
    for path in sorted(help_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = _page_title(text, path.stem)
        pages.append(
            Document(
                page_content=text,
                metadata={"file": path.name, "title": title},
            )
        )
    return pages


def split_pages(pages: list[Document], max_chars: int = DEFAULT_MAX_CHARS) -> list[Document]:
    """Split help pages into section chunks of at most *max_chars* characters.

    Splits at ``## `` headings, then splits long sections again with a small
    overlap (K2). Every chunk keeps ``file``, ``title``, ``heading`` and
    ``source`` (``"Title › Heading"``) in its metadata. Empty sections are
    skipped. Args: pages: loaded help pages; max_chars: maximum characters per
    chunk.
    """
    if max_chars <= 0:
        raise ValueError("max_chars must be a positive integer")

    overlap = max(1, min(100, max_chars // 4))
    chunks: list[Document] = []
    for page in pages:
        file_name = str(page.metadata.get("file", ""))
        title = str(page.metadata.get("title") or file_name)
        sections = _split_sections(page.page_content, title)
        for heading, body in sections:
            for piece in _split_text(body, max_chars, overlap):
                chunks.append(
                    Document(
                        page_content=piece,
                        metadata={
                            "file": file_name,
                            "title": title,
                            "heading": heading,
                            "source": f"{title} › {heading}",
                        },
                    )
                )
    return chunks


def _page_title(text: str, fallback: str) -> str:
    """Return the first ``# `` heading in *text*, or *fallback* if absent."""
    for line in text.splitlines():
        if line.startswith("# ") and not line.startswith("## "):
            return line[2:].strip() or fallback
    return fallback


def _split_sections(text: str, title: str) -> list[tuple[str, str]]:
    """Return ``(heading, body)`` pairs from a Markdown help page."""
    sections: list[tuple[str, str]] = []
    heading: str | None = None
    lines: list[str] = []

    for line in text.splitlines():
        if line.startswith("## "):
            body = "\n".join(lines).strip()
            if body:
                sections.append((heading or title, body))
            heading = line[3:].strip() or title
            lines = []
        elif line.startswith("# ") and not line.startswith("## ") and heading is None:
            # The page title is stored in metadata, not part of a section body.
            continue
        else:
            lines.append(line)

    body = "\n".join(lines).strip()
    if body:
        sections.append((heading or title, body))
    return sections


def _split_text(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split *text* into <= *max_chars* pieces, with *overlap* characters shared."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    pieces: list[str] = []
    start = 0
    length = len(cleaned)
    while start < length:
        end = min(start + max_chars, length)
        if end < length:
            cut = cleaned.rfind(" ", start + max_chars // 2, end)
            if cut > start:
                end = cut
        pieces.append(cleaned[start:end].strip())
        if end >= length:
            break

        next_start = max(start + 1, end - overlap)
        space = cleaned.find(" ", next_start, min(next_start + overlap, length))
        if space != -1:
            next_start = space + 1
        start = next_start
    return [piece for piece in pieces if piece]


def build_index(
    client: Any,
    embeddings: Embeddings,
    collection: str = DEFAULT_COLLECTION,
    folder: str = DEFAULT_HELP_FOLDER,
) -> dict[str, int]:
    """Build the help-center vector index and return page/chunk counts.

    Loads pages from *folder*, splits them into chunks, clears existing index
    content for *collection*, embeds chunks with *embeddings*, and stores them.
    Rebuilding is idempotent (no duplicate chunks). Args: client: vector store
    or Pinecone client; embeddings: embedding model to use; collection: index
    name; folder: help pages folder.
    """
    pages = load_help_pages(folder)
    chunks = split_pages(pages)

    if _is_vector_store(client):
        _rebuild_vector_store(client, embeddings, chunks)
    else:
        _rebuild_pinecone_index(client, embeddings, collection, chunks)

    return {"pages": len(pages), "chunks": len(chunks)}


def _is_vector_store(client: Any) -> bool:
    """Return True when *client* behaves like a LangChain vector store."""
    return hasattr(client, "add_documents") and hasattr(client, "similarity_search_with_score")


def _rebuild_vector_store(client: Any, embeddings: Embeddings, chunks: list[Document]) -> None:
    """Clear and refill an in-memory/LangChain vector store."""
    store_data = getattr(client, "store", None)
    if isinstance(store_data, dict) and store_data:
        delete = getattr(client, "delete", None)
        if callable(delete):
            delete(list(store_data.keys()))
        else:
            store_data.clear()

    # Ensure the passed embeddings object is used (K3: same model for index/search).
    if hasattr(client, "embedding"):
        client.embedding = embeddings
    if hasattr(client, "embeddings"):
        # Some vector stores expose a read-only property; ignore if not settable.
        try:
            client.embeddings = embeddings
        except Exception:
            pass

    if chunks:
        client.add_documents(list(chunks))


def _get_pinecone_index(client: Any, collection: str) -> Any:
    """Return a Pinecone index object from a client or index-like object."""
    if hasattr(client, "Index"):
        return client.Index(collection)
    if hasattr(client, "index"):
        return client.index(collection)
    raise AttributeError("Pinecone client must provide Index(name) or index(name).")


def _rebuild_pinecone_index(
    client: Any,
    embeddings: Embeddings,
    collection: str,
    chunks: list[Document],
) -> None:
    """Clear and refill a Pinecone index/collection using the passed embeddings."""
    index = _get_pinecone_index(client, collection)

    # Clear existing content so rebuild is idempotent (K5).
    for kwargs in ({"delete_all": True, "namespace": ""}, {"delete_all": True}):
        try:
            index.delete(**kwargs)
            break
        except TypeError:
            continue
        except Exception:
            # Index/namespace may not exist yet; proceed to upsert.
            break

    if not chunks:
        return

    vectors = embeddings.embed_documents([chunk.page_content for chunk in chunks])
    records: list[dict[str, Any]] = []
    for i, (chunk, vector) in enumerate(zip(chunks, vectors)):
        metadata = dict(chunk.metadata)
        metadata["text"] = chunk.page_content
        records.append(
            {
                "id": _chunk_id(chunk, i),
                "values": vector,
                "metadata": metadata,
            }
        )

    # Upsert in batches to avoid oversized requests.
    batch_size = 100
    for start in range(0, len(records), batch_size):
        batch = records[start : start + batch_size]
        try:
            index.upsert(vectors=batch, namespace="")
        except TypeError:
            index.upsert(vectors=batch)


def _chunk_id(chunk: Document, position: int) -> str:
    """Return a deterministic chunk id so rebuilds do not create duplicates."""
    file_name = str(chunk.metadata.get("file", "page"))
    heading = str(chunk.metadata.get("heading", "section"))
    safe_file = "".join(ch if ch.isalnum() else "-" for ch in file_name).strip("-").lower()
    safe_heading = "".join(ch if ch.isalnum() else "-" for ch in heading).strip("-").lower()
    return f"{safe_file}-{safe_heading}-{position}"


class HelpSearch:
    """Search the help-center index and return the best matching chunks (K6-K8)."""

    def __init__(
        self,
        client: Any,
        embeddings: Embeddings,
        collection: str = DEFAULT_COLLECTION,
        min_score: float = DEFAULT_MIN_SCORE,
        help_folder: str | None = None,
        keyword_weight: float = DEFAULT_KEYWORD_WEIGHT,
    ) -> None:
        """Store search dependencies. Args: client, embeddings, collection, min_score, help_folder, keyword_weight."""
        self._client = client
        self._embeddings = embeddings
        self._collection = collection
        self._min_score = min_score
        self._help_folder = help_folder
        self._keyword_weight = float(keyword_weight)
        self._keyword_index: tuple[list[dict[str, Any]], dict[str, int], int] | None = None

    def search(self, query: str) -> dict[str, Any]:
        """Return up to 3 best chunks for *query* using vector + keyword fusion (K6-K8, B1)."""
        empty: dict[str, Any] = {"found": False, "results": [], "error": None}
        if not isinstance(query, str) or not query.strip():
            return empty

        try:
            if _is_vector_store(self._client):
                results = self._search_vector_store(query)
            else:
                results = self._search_pinecone(query)
        except Exception as exc:  # noqa: BLE001
            return {"found": False, "results": [], "error": f"Help search unavailable: {exc}"}

        fused = self._fuse_keyword_results(query, results)
        filtered = [r for r in fused if float(r["score"]) >= self._min_score]
        filtered.sort(key=lambda r: float(r["score"]), reverse=True)
        top = filtered[:3]
        return {"found": bool(top), "results": top, "error": None}

    def _fuse_keyword_results(
        self, query: str, vector_results: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Boost vector hits with lexical overlap and add exact-keyword chunks (B1)."""
        terms = _tokenize(query)
        if not terms:
            return vector_results
        chunks, df, total = self._load_keyword_index()
        if total == 0:
            return vector_results

        query_weights = {term: math.log((total + 1) / (df.get(term, 0) + 1)) + 1.0 for term in terms}
        query_weight_sum = sum(query_weights.values()) or 1.0
        candidates: dict[str, dict[str, Any]] = {}
        for row in vector_results:
            key = str(row.get("file") or row.get("source") or row.get("text", "")[:60])
            if key and key not in candidates:
                candidates[key] = dict(row)
        for chunk in chunks:
            score = _keyword_score(terms, query_weights, query_weight_sum, chunk["terms"])
            if score <= 0.0:
                continue
            key = str(chunk["file"])
            if key in candidates:
                base = float(candidates[key]["score"])
                candidates[key]["score"] = min(1.0, base + self._keyword_weight * score)
            else:
                candidates[key] = {
                    "text": chunk["text"],
                    "source": chunk["source"],
                    "file": chunk["file"],
                    "score": min(1.0, self._keyword_weight * score),
                }
        return list(candidates.values())

    def _load_keyword_index(self) -> tuple[list[dict[str, Any]], dict[str, int], int]:
        """Lazily load local help chunks and their term document frequencies (B1)."""
        if self._keyword_index is None:
            folder = self._help_folder or str(_DEFAULT_HELP_DIR)
            try:
                chunks = split_pages(load_help_pages(folder))
            except Exception:  # noqa: BLE001
                chunks = []
            entries: list[dict[str, Any]] = []
            df: dict[str, int] = {}
            for doc in chunks:
                terms = set(_tokenize(doc.page_content))
                for term in terms:
                    df[term] = df.get(term, 0) + 1
                entries.append(
                    {
                        "file": str(doc.metadata.get("file", "")),
                        "source": str(doc.metadata.get("source", "")),
                        "text": doc.page_content,
                        "terms": terms,
                    }
                )
            self._keyword_index = (entries, df, len(entries))
        return self._keyword_index

    def _search_vector_store(self, query: str) -> list[dict[str, Any]]:
        """Embed *query* with the passed embeddings and search a vector store."""
        vector = self._embeddings.embed_query(query)
        by_vector = getattr(self._client, "similarity_search_with_score_by_vector", None)
        if callable(by_vector):
            pairs = by_vector(vector, k=3)
        else:
            # Fallback for store stubs that only implement text search.
            self._embeddings.embed_query(query)
            pairs = self._client.similarity_search_with_score(query, k=3)
        return [_result_from_pair(doc, score) for doc, score in pairs]

    def _search_pinecone(self, query: str) -> list[dict[str, Any]]:
        """Query the configured Pinecone index using the passed embeddings."""
        vector = self._embeddings.embed_query(query)
        index = _get_pinecone_index(self._client, self._collection)
        try:
            response = index.query(vector=vector, top_k=3, include_metadata=True, namespace="")
        except TypeError:
            response = index.query(vector=vector, top_k=3, include_metadata=True)
        matches = getattr(response, "matches", None)
        if matches is None and isinstance(response, dict):
            matches = response.get("matches", [])
        results: list[dict[str, Any]] = []
        for match in matches or []:
            if isinstance(match, dict):
                meta = match.get("metadata", {}) or {}
                score = float(match.get("score", 0.0) or 0.0)
            else:
                meta = getattr(match, "metadata", None) or {}
                score = float(getattr(match, "score", 0.0) or 0.0)
            results.append(
                {
                    "text": str(meta.get("text", "")),
                    "source": str(meta.get("source", "")),
                    "file": str(meta.get("file", "")),
                    "score": score,
                }
            )
        return results


def _tokenize(text: str) -> list[str]:
    """Return unique lowercase lexical terms from *text*, excluding short stopwords."""
    tokens = re.findall(r"[^\W_]+", str(text).lower(), flags=re.UNICODE)
    return sorted({t for t in tokens if len(t) >= 2 and t not in _STOPWORDS})


def _keyword_score(
    query_terms: list[str],
    query_weights: dict[str, float],
    query_weight_sum: float,
    chunk_terms: set[str],
) -> float:
    """Return IDF-weighted query-term coverage for one chunk (0..1)."""
    matched = sum(w for term, w in query_weights.items() if term in chunk_terms)
    return matched / query_weight_sum if query_weight_sum else 0.0


def _result_from_pair(doc: Document, score: float) -> dict[str, Any]:
    """Convert a LangChain (doc, score) pair to the contract result shape."""
    return {
        "text": doc.page_content,
        "source": str(doc.metadata.get("source", "")),
        "file": str(doc.metadata.get("file", "")),
        "score": float(score),
    }
