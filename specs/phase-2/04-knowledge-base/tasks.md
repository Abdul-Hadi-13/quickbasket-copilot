# Tasks: Help center knowledge base

- Plan: specs/phase-2/04-knowledge-base/plan.md
- Spec: specs/phase-2/04-knowledge-base/spec.md

Each task is 30 minutes or less. Tests first, then code, one task at a time.

- [x] 1 (K1, K2, ~20 min): Write failing tests for `load_help_pages` and `split_pages` (`K1-a`, `K2-a`, `K2-b`) using `data/help/07-refund-policy.md` and a > 800-char section | Files: tests/test_knowledge.py | Done when: the 3 tests run and fail (no `copilot/knowledge.py` yet)
- [x] 2 (K1, K2, ~25 min): Build `load_help_pages(folder="data/help")` and `split_pages(pages, max_chars=800)` with metadata `file`, `title`, `heading`, `source` | Files: copilot/knowledge.py | Done when: task 1 tests pass and Phase 1 tests still pass (`uv run pytest`)
- [x] 3 (K3, K4, ~20 min): Write failing tests for `build_index` (`K3-a`, `K4-a`, `K4-b`) using `fake_embeddings()`, `memory_vector_store()` and a stub client to verify index/collection name | Files: tests/test_knowledge.py | Done when: the 3 tests run and fail
- [x] 4 (K3, K4, ~25 min): Build `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")` returning `{"pages": int, "chunks": int}`; clear/recreate index content and store all embedded chunks | Files: copilot/knowledge.py | Done when: task 3 tests pass
- [x] 5 (K5, ~15 min): Write failing tests for rebuild (`K5-a`, `K5-b`) — first rebuild prints `20` pages and chunk count; second rebuild prints the same counts with no duplicates | Files: tests/test_knowledge.py | Done when: the 2 tests run and fail
- [x] 6 (K5, ~20 min): Add `rebuild-index` to `copilot/cli.py` using `get_embeddings()`, `get_vector_client()`, `build_index(...)`, printing page and chunk counts | Files: copilot/cli.py | Done when: task 5 tests pass and Phase 1 CLI commands still work
- [x] 7 (K6, K7, K8, ~25 min): Write failing tests for `HelpSearch.search` (`K6-a`, `K7-a`, `K8-a`) with real `data/help/12-kettle-care.md` / `06-payment-methods.md` text, weak unrelated query, and a failing store stub | Files: tests/test_knowledge.py | Done when: the 3 tests run and fail
- [x] 8 (K6, K7, K8, ~25 min): Build `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` and `search(query)` returning `{"found", "results", "error"}` (max 3, best first, cutoff, no crash on error) | Files: copilot/knowledge.py | Done when: task 7 tests pass
- [x] Last (~10 min): Run `uv run pytest`, verify all 11 K criterion tests + 3 setup tests + Phase 1 tests pass, check `git status` has no `.env`/keys/`db/` | Files: specs/phase-2/04-knowledge-base/spec.md | Done when: all tests are green and spec status is set to Checked (Done after merge)
