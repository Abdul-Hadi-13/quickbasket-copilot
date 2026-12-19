# Tasks: Backend API and database persistence

- Plan: specs/05-backend-api/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (B1–B6): Install `fastapi`, `uvicorn`, `psycopg[binary]`, and dev `httpx`, and write failing FastAPI tests in `tests/test_api.py` | Files: pyproject.toml, uv.lock, tests/test_api.py | Done when: `uv run pytest tests/test_api.py` runs and fails
- [ ] 2 (B5, B6): Build `copilot/db.py` (`InMemoryRepository` and `NeonRepository`) and document `DATABASE_URL` in `.env.example` | Files: copilot/db.py, .env.example | Done when: repository layer is ready for `copilot/api.py`
- [ ] 3 (B1–B6): Build `copilot/api.py` with `create_app(...)` and all customer/staff endpoints | Files: copilot/api.py | Done when: all 8 tests in `tests/test_api.py` pass
- [ ] Last: run `uv run pytest -v`, verify endpoints with `uvicorn`, set spec status to Done | Done when: all tests are green
