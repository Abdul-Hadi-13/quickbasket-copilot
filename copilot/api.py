"""FastAPI app for QuickBasket web portals."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from copilot.db import InMemoryRepository, get_repository
from copilot.logs import summarize_logs
from copilot.runtime import Runtime


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    thread_id: str | None = None
    role: str = "customer"


class ResumeRequest(BaseModel):
    thread_id: str
    approve: bool
    reason: str = ""


class StaffLoginRequest(BaseModel):
    password: str


def _read_last_logs(path: str, last: int) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    import json

    lines = [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    out: list[dict[str, Any]] = []
    for raw in lines[-max(last, 0):]:
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                out.append(obj)
        except json.JSONDecodeError:
            out.append({"raw": raw})
    return out


def create_app(
    model: Any = None,
    data_dir: str = "data",
    log_path: str = "logs/copilot.jsonl",
    today: str | None = None,
    staff_password: str | None = None,
    repository: Any = None,
) -> FastAPI:
    """Create FastAPI app. Pass model/repository for tests to avoid real services."""
    app = FastAPI(title="QuickBasket Support Copilot API")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if repository is not None:
        repo = repository
    elif model is not None:
        # Injected models mean tests/offline runs: never touch a real database.
        repo = InMemoryRepository()
    else:
        repo = get_repository()
    runtime = Runtime(
        model=model,
        data_dir=data_dir,
        log_path=log_path,
        today=today,
        repository=repo,
    )
    app.state.runtime = runtime
    app.state.repository = repo
    configured_password = (staff_password if staff_password is not None else os.getenv("STAFF_PORTAL_PASSWORD", "")).strip()
    staff_tokens: set[str] = set()

    def require_staff(authorization: str | None = Header(default=None)) -> None:
        if not configured_password:
            # No password configured: allow local/dev access but make this explicit.
            return
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Staff login required.")
        token = authorization.removeprefix("Bearer ").strip()
        if token not in staff_tokens:
            raise HTTPException(status_code=401, detail="Invalid or expired staff session.")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "quickbasket-copilot"}

    @app.post("/api/staff/login")
    def staff_login(req: StaffLoginRequest) -> dict[str, Any]:
        if not configured_password:
            token = secrets.token_urlsafe(24)
            staff_tokens.add(token)
            return {"ok": True, "token": token, "mode": "dev-no-password"}
        if not secrets.compare_digest(req.password, configured_password):
            raise HTTPException(status_code=401, detail="Wrong password.")
        token = secrets.token_urlsafe(24)
        staff_tokens.add(token)
        return {"ok": True, "token": token}

    @app.post("/api/staff/logout")
    def staff_logout(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        if authorization and authorization.startswith("Bearer "):
            staff_tokens.discard(authorization.removeprefix("Bearer ").strip())
        return {"ok": True}

    @app.post("/api/chat")
    def chat(req: ChatRequest) -> dict[str, Any]:
        try:
            return runtime.start_chat(req.message, req.thread_id)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"Chat error: {exc}") from exc

    @app.post("/api/chat/resume")
    def chat_resume(req: ResumeRequest, _staff: None = Depends(require_staff)) -> dict[str, Any]:
        reason = req.reason.strip() or ("Approved by staff" if req.approve else "Rejected by staff")
        try:
            result = runtime.resume_chat(req.thread_id, req.approve, reason)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"Resume error: {exc}") from exc
        if result.get("error") == "no_pending_approval":
            raise HTTPException(status_code=409, detail=result["reply"])
        return result

    @app.post("/api/chat/new")
    def chat_new() -> dict[str, Any]:
        return {"thread_id": runtime.new_thread()}

    @app.get("/api/logs/summary")
    def logs_summary(_staff: None = Depends(require_staff)) -> dict[str, Any]:
        return summarize_logs(log_path)

    @app.get("/api/logs")
    def logs(last: int = 20, _staff: None = Depends(require_staff)) -> dict[str, Any]:
        return {"items": _read_last_logs(log_path, last)}

    @app.get("/api/approvals")
    def approvals(_staff: None = Depends(require_staff)) -> dict[str, Any]:
        return {"items": runtime.list_pending_approvals()}

    @app.get("/api/tickets")
    def tickets(_staff: None = Depends(require_staff)) -> dict[str, Any]:
        return {"items": runtime.store.list_tickets()}

    @app.get("/api/refunds")
    def refunds(_staff: None = Depends(require_staff)) -> dict[str, Any]:
        return {"items": runtime.store.list_refunds()}

    @app.get("/api/orders/{order_id}")
    def get_order(order_id: str, _staff: None = Depends(require_staff)) -> dict[str, Any]:
        order = runtime.store.get_order(order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        return order

    @app.get("/api/products")
    def products(q: str = "", _staff: None = Depends(require_staff)) -> dict[str, Any]:
        return {"items": runtime.store.find_products(q)}

    return app

