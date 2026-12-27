"""Vercel FastAPI entrypoint: serves the Phase 2 web chat, /staff and /api/* together."""

from copilot.api import create_app

app = create_app()
