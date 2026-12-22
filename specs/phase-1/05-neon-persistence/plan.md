# Plan: Persistent Neon Storage for the Web Portals

- Spec: specs/05-neon-persistence/spec.md

## 1. Approach
Extend the persistence layer with generic checkpoint storage and teach the web runtime to accept a repository. When `DATABASE_URL` is set, the API creates the persistent repository; otherwise it keeps the offline repository. The runtime writes pending approvals, tickets, refunds, and conversation messages to the repository, hydrates the store from it on startup, and gives the agent a checkpointer that saves and reloads its state through the same repository. No business rule, guardrail, tool name, API response, or UI element changes.

## 2. Files
| File | New/changed | What it does |
|---|---|---|
| specs/05-neon-persistence/spec.md | new | WHAT/WHY |
| specs/05-neon-persistence/plan.md | new | HOW |
| specs/05-neon-persistence/tasks.md | new | Steps |
| tests/test_persistence.py | new | Failing tests first (fake model + offline repository only) |
| copilot/db.py | changed | Add checkpoint save/load methods to both repositories |
| copilot/checkpoints.py | new | JSON-backed checkpointer that delegates persistence to a repository |
| copilot/runtime.py | changed | Accept a repository, persist approvals/messages, hydrate store, use persistent checkpointer |
| copilot/api.py | changed | Pass the configured repository into the runtime |
| copilot/store.py | changed | Add a small restore method for previously recorded tickets/refunds |
| .env.example | changed | Document `DATABASE_URL` without a secret value |
| README.md | changed | Explain how to enable persistence locally and on Vercel/Render |

## 3. Data flow
- Startup: repository -> restore tickets/refunds into the store -> load checkpoints into the saver.
- Chat: agent run -> pending approval written to repository -> messages written to repository -> tickets/refunds synced to repository.
- Resume: pending approval read from repository -> agent resumes from the loaded checkpoint -> approval cleared -> tickets/refunds synced.
- Staff endpoints: approvals and operational lists read from the repository/store as before.

## 4. Functions
| Function | Input | Output | Notes |
|---|---|---|---|
| `Repository.save_checkpoints(state)` | plain dict | none | Stores serialized checkpoint state |
| `Repository.load_checkpoints()` | none | dict or None | Returns stored state, or None when empty |
| `PersistentCheckpointer(repository)` | repository | checkpointer | Subclasses the in-memory saver and persists after writes |
| `Store.restore_records(tickets, refunds)` | two lists | none | Replaces empty in-memory records with saved ones |
| `Runtime(..., repository=None)` | optional repository | runtime | No repository keeps current behavior |
| `create_app(..., repository=None)` | optional repository | FastAPI app | Repository injected for tests |

## 5. Test plan
| Test | Criterion | File |
|---|---|---|
| `test_NP1a_no_database_keeps_offline_behavior` | NP1-a | tests/test_persistence.py |
| `test_NP1b_repository_is_used_by_runtime` | NP1-b | tests/test_persistence.py |
| `test_NP2a_pending_approval_survives_restart` | NP2-a | tests/test_persistence.py |
| `test_NP2b_records_survive_restart` | NP2-b | tests/test_persistence.py |
| `test_NP3a_resume_after_restart_records_refund` | NP3-a | tests/test_persistence.py |
| `test_NP4a_checkpoint_state_survives_restart` | NP4-a | tests/test_persistence.py |

## 6. Risks
- Checkpoint state contains binary blobs and tuple keys; encode them into JSON-safe values and decode on load.
- Hydrated records must not change generated refund/ticket ID numbering.
- Real Neon needs `sslmode=require`; this is documented, not hardcoded.
- No real database is available in this environment, so only the offline repository is exercised in tests; the SQL path uses the same methods as the existing repository.
