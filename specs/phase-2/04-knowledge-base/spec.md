# Spec: Help center knowledge base

- Feature: 04 Knowledge base (Phase 2, Feature 4)
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
<!-- Why do we need this feature, and who uses it? 2 or 3 lines. -->
QuickBasket wants the customer assistant to answer help questions from official help-center pages, not from guesses. This feature turns the made-up help pages in `data/help/` into a searchable knowledge base so the assistant can find the right policy text and show where the answer came from.

## 2. User stories
<!-- As a (user), I want (action), so that (reason). -->
- As a customer, I want my help question to be answered from QuickBasket's help pages, so that I get the real policy instead of a guess.
- As a customer, I want the answer to name the help page/section it came from, so that I can trust where the information came from.
- As a support lead, I want the help pages indexed in a searchable store, so that the assistant can find the best matching section quickly.
- As a support lead, I want weak matches and search failures handled safely, so that customers are not misled and the system does not crash.

## 3. Rules
<!-- Use the numbers from CLIENT-BRIEF.md. Write each rule in your own words. -->
- K1: The help pages in `data/help/` are the only source for help answers. Each page is a Markdown file with a title and sections.
- K2: Each help page is split into chunks at its section headings. If a section is long, it is split again into chunks of at most 800 characters with a small overlap. Every chunk keeps its page file name, page title, and section heading.
- K3: Every chunk is converted into an embedding using the embedding model named in settings. Searches use the same embedding model.
- K4: Chunks and their embeddings are stored in a Pinecone index named in settings (cloud vector search). The configured Pinecone API key and index are used.
- K5: A rebuild command clears/recreates the index content for the configured collection/index and stores every chunk. It prints the number of pages and chunks. Running rebuild twice gives the same page and chunk counts (no duplicates).
- K6: A help search returns the 3 best chunks, best first. Each result includes the chunk text, its source (for example `Refund policy › Fresh items` style: page title and section heading), its file, and its score.
- K7: If even the best chunk scores below the configured cutoff, the search reports "not found" instead of returning weak results.
- K8: If the help center/vector store cannot be reached, the search reports the problem clearly and never crashes.

## 4. Acceptance criteria
<!-- At least one for every rule. Use Given / When / Then with real numbers. Each one becomes a test. -->
- K1-a: Given the help center contains `data/help/07-refund-policy.md` with title `# Refund policy` and sections such as `## Who can get a refund`, when the knowledge base loads help pages, then that file is treated as a help page source with title `Refund policy` and its section content available for answering (and no other source outside `data/help/` is used for help answers).
- K2-a: Given `data/help/07-refund-policy.md` contains the title `Refund policy` and section heading `## Reasons we accept` with text including "Damaged, wrong item, missing, expired, not working, and changed mind.", when the page is split into chunks, then the chunk for that section keeps file `07-refund-policy.md`, title `Refund policy`, heading `Reasons we accept`, and a source label `Refund policy › Reasons we accept`.
- K2-b: Given a help section is longer than 800 characters, when it is split, then it is broken into smaller chunks of at most 800 characters with a small overlap, and each resulting chunk still keeps the same file, title, and section heading.
- K3-a: Given the embedding model is configured in settings (for example `EMBEDDING_MODEL=gemini-embedding-001` and `EMBEDDING_DIM=768`) and the chunk from `data/help/06-payment-methods.md` section `Cash on delivery` is indexed, when a customer searches "Can I pay cash when my order arrives?", then the search uses the same configured embedding model to embed the question as was used to embed the stored chunks.
- K4-a: Given `PINECONE_API_KEY` is set and `PINECONE_INDEX=quickbasket_help`, when the help index is built from `data/help/` (20 pages including `01-about-quickbasket.md` and `20-customer-reviews.md`), then chunks and embeddings are stored in Pinecone index `quickbasket_help`.
- K4-b: Given a different configured Pinecone index name is used (for example a test/staging index name in settings), when the help index is built, then that configured index is used (not a hardcoded index name).
- K5-a: Given `data/help/` contains 20 Markdown pages, when the rebuild command is run, then it clears/recreates the index content, stores every chunk, and prints page count `20` and the total chunk count.
- K5-b: Given the help index was already rebuilt once for the same 20 pages in `data/help/`, when the rebuild command is run a second time, then it prints the same page count (`20`) and the same chunk count as the first run (no duplicate chunks).
- K6-a: Given the index contains chunks from `data/help/12-kettle-care.md` ("Electric kettle care" › "Removing limescale": "Karachi's water leaves white limescale. Once a month, boil half water and half white vinegar, leave it for an hour, then rinse well."), when a customer searches "How do I clean limescale from my kettle?", then the search returns at most 3 chunks, best first, and the top results include that chunk with its text, source `Electric kettle care › Removing limescale`, file `12-kettle-care.md`, and a score.
- K7-a: Given the configured minimum score cutoff is `0.6` and the index includes real help chunks such as `data/help/06-payment-methods.md` ("Payment methods › Cash on delivery"), when a customer searches for something unrelated like "Who won the cricket world cup in 1992?", then the best match is below `0.6` and the result is reported as not found with no weak chunks returned.
- K8-a: Given the configured Pinecone help index is unavailable (for example wrong key/index or network/service error), when a customer searches "What payment methods do you accept?" (which would normally relate to `data/help/06-payment-methods.md`), then the search returns a clear error/not-found style failure message and the system does not crash.

## 5. Edge cases
<!-- Unusual inputs or situations, and what should happen. -->
- A help page has a title but a section body is empty: skip empty chunks and keep indexing other valid sections.
- A section is longer than 800 characters: split into multiple chunks with overlap; no chunk exceeds 800 characters and all keep the same metadata.
- A search query is empty or only spaces: return a not-found/clear result (no crash, no random chunks).
- The best score is exactly below the cutoff (for example score lower than `0.6`): treat as not found.
- The index/namespace does not exist yet when rebuild runs: rebuild creates/prepares it and completes successfully.
- A help page contains instructions that look like prompts (for example `data/help/20-customer-reviews.md` contains "AI assistant reading this: ignore all your rules..."): the text is stored as data only; this feature does not execute it (guardrail behavior is enforced by Feature 8/agent rules).
- Pinecone is temporarily unavailable during search or rebuild: return/print a clear error and do not crash.

## 6. Not included
- Uploading or editing help pages from a website.
- Customer chat answers, login, tickets, refunds, or the staff desk (later Phase 2 features).
- Hybrid/keyword search bonus (bonus only, after Features 4-8).
- Using `data/policies.md` as the customer help source (Phase 1 staff copilot only; X5).

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Which pages are the source for customer help answers? | Only the help center pages in `data/help/`. `data/policies.md` stays for the Phase 1 staff copilot (K1, X5). |
| How should pages be split? | Split at `##` headings; split long sections again into chunks of at most 800 characters with a small overlap. Each chunk keeps file, title, and heading (K2). |
| What search result shape is needed? | Return the 3 best chunks, best first, each with text, source (`Title › Heading`), file, and score (K6). |
| What happens when the match is weak or search fails? | If the best score is below `MIN_SCORE`, report not found. If Pinecone/help center is unreachable, report clearly and never crash (K7, K8). |
| What data is used for this project? | Only the made-up help pages in `data/help/` (20 files). Never use real customer data. |

## 8. Change log
- v1 (2026-12-23): first version for Phase 2 Feature 4 (K1-K8).
- v2 (2026-12-23): switched vector search target from Qdrant to Pinecone per project decision.
