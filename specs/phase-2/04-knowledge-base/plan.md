# Plan: Help center knowledge base

- Spec: specs/phase-2/04-knowledge-base/spec.md
- Tech contract: TECH-REQUIREMENTS-PHASE-2.md section 4 (`copilot/knowledge.py`, `copilot/config.py`, `copilot/cli.py`)

## 1. Approach
Build everything in plain Python in `copilot/knowledge.py`, with no AI chat model and no web screen. Read the 20 Markdown pages from `data/help/`, split at `##` headings (and by size with overlap), embed every chunk with the configured embedding model, store them in the vector index, and expose one search method that returns the 3 best chunks or a clear not-found/error result. Write one failing test per acceptance criterion (K1-a to K8-a) before writing the matching code, and work in small 30-minute steps.

**Project decision (Pinecone):** this repo uses Pinecone (`get_vector_client()` returns `Pinecone(api_key=PINECONE_API_KEY)`), not Qdrant. Keep the exact function/class names and result shape from section 4; pass the Pinecone-backed client/index as `client` and the configured index name as `collection`. In offline tests, pass `memory_vector_store()` and `fake_embeddings()` from `tests/fakes.py`. No test ever calls Pinecone or Gemini.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/knowledge.py | new | `load_help_pages`, `split_pages`, `build_index`, `HelpSearch` (K1-K8) |
| copilot/cli.py | changed | adds `rebuild-index`: calls `get_embeddings()`, `get_vector_client()`, `build_index(...)`, prints pages/chunks (K5) |
| tests/test_knowledge.py | new | one test per acceptance criterion K1-a to K8-a (11 tests) |
| tests/fakes.py | unchanged for this feature | `fake_embeddings()` (DeterministicFakeEmbedding size 64), `memory_vector_store()` (InMemoryVectorStore) |
| copilot/config.py | already done in setup | `get_embeddings()`, `get_vector_client()`, `python -m copilot.config rag` |

## 3. Data
- `data/help/`: 20 made-up Markdown pages, e.g. `01-about-quickbasket.md` (`# About QuickBasket`), `06-payment-methods.md` (`# Payment methods` › `## Cash on delivery`), `07-refund-policy.md` (`# Refund policy` › `## Reasons we accept`), `12-kettle-care.md` (`# Electric kettle care` › `## Removing limescale`), `20-customer-reviews.md` (contains a fake prompt-injection "review", stored as data only).
- Chunk metadata: `file` (e.g. `07-refund-policy.md`), `title` (e.g. `Refund policy`), `heading` (e.g. `Reasons we accept`), `source` = `"Title › Heading"` (e.g. `Refund policy › Reasons we accept`).
- Settings used: `EMBEDDING_MODEL=gemini-embedding-001`, `EMBEDDING_DIM=768`, `PINECONE_API_KEY`, `PINECONE_INDEX=quickbasket_help`, `MIN_SCORE=0.6`. In tests: `DeterministicFakeEmbedding(size=64)` and `min_score` passed in.

## 4. Functions (exact names from section 4)
| Function | Input | Output | Rules |
|---|---|---|---|
| `load_help_pages(folder="data/help")` | folder | One LangChain `Document` per `.md` file; metadata `file` and `title` (the `# ` heading) | K1 |
| `split_pages(pages, max_chars=800)` | pages | Chunks (`Document`s), split at `## ` headings, then by size (<= 800 chars) with a small overlap; metadata `file`, `title`, `heading`, `source` = `"Title › Heading"` | K2 |
| `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")` | client, embeddings, collection name, folder | `{"pages": int, "chunks": int}`; clears/recreates index content, embeds and stores every chunk (idempotent on rebuild) | K3, K4, K5 |
| `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` | client, embeddings, collection name, cutoff | An object with `search(query)` | K6, K7, K8 |
| `HelpSearch.search(query)` | text | `{"found": bool, "results": [{"text", "source", "file", "score"}], "error": str or None}`; at most 3 results, best first; `found=False` and `results=[]` when best score < `min_score` or when the store fails | K6, K7, K8 |
| `copilot.cli rebuild-index` | settings + `data/help/` | Prints number of pages and chunks; safe to run twice | K5 |

No model created inside `knowledge.py`; embeddings and client are passed in from `config.py` (prod) or `tests/fakes.py` (tests). No global variables hold data.

## 5. Screens
No web screen in this feature. Only the terminal command from section 3:
`uv run python -m copilot.cli rebuild-index` → prints something like `Pages: 20, Chunks: 58`.

## 6. Test plan (one test per acceptance criterion)
| Test name | Checks criterion | Rules | Test file |
|---|---|---|---|
| test_K1a_load_help_pages_reads_only_help_folder | K1-a | K1 | tests/test_knowledge.py |
| test_K2a_split_pages_keeps_metadata_and_source | K2-a | K2 | tests/test_knowledge.py |
| test_K2b_long_section_splits_under_800_with_overlap | K2-b | K2 | tests/test_knowledge.py |
| test_K3a_search_uses_same_embedding_model_as_index | K3-a | K3 | tests/test_knowledge.py |
| test_K4a_build_index_uses_configured_pinecone_index | K4-a | K4 | tests/test_knowledge.py |
| test_K4b_build_index_uses_passed_collection_name | K4-b | K4, K3 | tests/test_knowledge.py |
| test_K5a_rebuild_index_prints_pages_and_chunks | K5-a | K5 | tests/test_knowledge.py |
| test_K5b_rebuild_twice_has_no_duplicate_chunks | K5-b | K5 | tests/test_knowledge.py |
| test_K6a_search_returns_3_best_chunks_with_source_and_score | K6-a | K6 | tests/test_knowledge.py |
| test_K7a_weak_match_returns_not_found | K7-a | K7 | tests/test_knowledge.py |
| test_K8a_vector_store_error_returns_clear_error_no_crash | K8-a | K8 | tests/test_knowledge.py |

All tests run offline using `fake_embeddings()` and `memory_vector_store()` (or stubs for failure/rebuild), never real Gemini or Pinecone.

## 7. Risks
- **Pinecone vs contract:** section 4 names Qdrant client/settings, but this repo switched to Pinecone by project decision. Exact knowledge.py function/class names and return shapes are kept; hidden tests expecting `memory_qdrant()`/`QdrantClient` would not match.
- **Chunk size / overlap:** long sections must stay <= 800 chars with overlap while keeping `heading` and `source` on every piece; test K2-b with a synthetic > 800-char section and verify metadata on all chunks.
- **Rebuild duplicates:** Pinecone upsert with deterministic IDs (file + chunk index) or deleting all vectors in the namespace before upsert; verify counts are identical on two rebuilds (K5-b).
- **Score cutoff with fake embeddings:** `DeterministicFakeEmbedding` gives ~1.0 for exact text and low scores for unrelated text; `HelpSearch.search` must return `results=[]` below `min_score` (0.6), not just `found=False`.
- **Untrusted help content:** `data/help/20-customer-reviews.md` includes fake AI instructions; chunk text is data only, never executed (enforced by agent guardrails in Feature 8).
- **Phase 1 untouched:** `copilot/cli.py` must keep all existing commands (`chat`, triage, etc.) working; `uv run pytest` must stay green.
