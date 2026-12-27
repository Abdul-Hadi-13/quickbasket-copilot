"""FastAPI app for QuickBasket web portals and Phase 2 customer backend (A8-A12)."""

from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from copilot.checkpoints import PersistentCheckpointer
from copilot.customer_agent import check_login, load_customers
from copilot.db import InMemoryRepository, NeonRepository, SqliteRepository, get_repository
from copilot.logs import log_event, summarize_logs
from copilot.runtime import Runtime
from copilot.safety import mask_pii
from copilot.store import _mask_phone

def _sse_event(name: str, payload: Any) -> str:
    """Format one Server-Sent Event frame with a JSON payload (B4)."""
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


_now = time.monotonic
_WINDOW_SECONDS = 600.0
_MAX_MESSAGES_PER_WINDOW = 20
_MAX_FAILED_LOGINS = 5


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


class CustomerLoginRequest(BaseModel):
    customer_id: str
    last4: str


class CustomerChatRequest(BaseModel):
    chat_id: str = Field(min_length=1)
    message: str = Field(min_length=1)


class StaffTicketReplyRequest(BaseModel):
    text: str = Field(min_length=1)


class StaffTicketStatusRequest(BaseModel):
    status: str = Field(min_length=1)


class StaffTicketRejectRequest(BaseModel):
    reason: str = Field(min_length=1)


def _read_last_logs(path: str, last: int) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    lines = [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    out: list[dict[str, Any]] = []
    for line in lines[-last:]:
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def _error_detail(detail: str) -> dict[str, str]:
    return {"detail": detail}


def create_app(
    model: Any = None,
    data_dir: str = "data",
    db_path: str | None = None,
    repository: Any = None,
    log_path: str = "logs/copilot.jsonl",
    staff_password: str | None = None,
    today: str | None = None,
    # Phase 2 (A8-A12) optional deps; keep old signature compatible.
    store: Any = None,
    desk: Any = None,
    search: Any = None,
    customers: dict[str, dict[str, Any]] | str | None = None,
    frontend_origin: str | None = None,
    max_messages: int | None = None,
) -> FastAPI:
    """Build the FastAPI app (Phase 1 portal + Phase 2 customer contract)."""
    load_dotenv()
    configured_password = (
        staff_password
        or os.getenv("STAFF_PASSWORD")
        or os.getenv("STAFF_PORTAL_PASSWORD")
    )
    if not configured_password:
        # Default only for local/dev. On hosted deployments require an explicit password.
        if os.getenv("VERCEL") or os.getenv("RENDER") or os.getenv("K_SERVICE"):
            configured_password = ""
        else:
            configured_password = "staff123"
    # Never allow the known default password on hosted deployments.
    if configured_password == "staff123" and (
        os.getenv("VERCEL") or os.getenv("RENDER") or os.getenv("K_SERVICE")
    ):
        configured_password = ""
    staff_portal_configured = bool(configured_password)
    allowed_origin = frontend_origin or os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
    configured_log_path = str(log_path)

    # Persistence: production factory uses get_repository() (DATABASE_URL / DB_PATH),
    # while tests injecting a fake model stay offline in memory unless repository/db_path is explicit.
    if repository is None:
        if db_path:
            repository = SqliteRepository(db_path)
        elif model is None and desk is None and store is None:
            try:
                repository = get_repository()
            except Exception:  # noqa: BLE001
                repository = InMemoryRepository()
        else:
            repository = InMemoryRepository()
    from copilot.store import Store  # local import to avoid cycles

    store_db_path = db_path or (
        repository.db_path if isinstance(repository, SqliteRepository) else None
    )
    phase1_store = (
        store
        if store is not None
        else Store(data_dir=data_dir, today=today, db_path=store_db_path)
    )
    runtime = Runtime(model=model, data_dir=data_dir, log_path=log_path, today=today, repository=repository)
    # If caller passed an explicit store (or fake-backed store), keep it as source of truth.
    if store is not None or today is not None:
        runtime.store = phase1_store
        # Rebuild agent to bind the provided store.
        from copilot.agent import build_agent
        runtime.agent = build_agent(model=runtime.model, store=runtime.store, checkpointer=runtime.checkpointer, log_path=log_path)

    # Phase 2 deps/state.
    if isinstance(customers, str) or customers is None:
        try:
            customer_map = load_customers(customers or "data/customers.json")
        except Exception:
            customer_map = {}
    else:
        customer_map = {str(k): dict(v) for k, v in customers.items()}
    message_limit = (
        int(os.getenv("MAX_MESSAGES_PER_10_MIN", str(_MAX_MESSAGES_PER_WINDOW)))
        if max_messages is None
        else int(max_messages)
    )
    # Shared, persistent Phase 2 ticket desk (audit #1/#2): one desk per app, backed by
    # Neon when DATABASE_URL is active, else the DB_PATH SQLite file, or memory in tests.
    from copilot.tickets import PostgresTicketDesk, TicketDesk

    if desk is not None:
        phase2_desk = desk
    elif isinstance(repository, NeonRepository):
        phase2_desk = PostgresTicketDesk(
            repository.database_url, log_path=configured_log_path
        )
    elif db_path or (model is None and store is None):
        desk_db_path = db_path or os.getenv("DB_PATH") or "db/quickbasket.db"
        phase2_desk = TicketDesk(db_path=desk_db_path, log_path=configured_log_path)
    else:
        phase2_desk = TicketDesk(":memory:", log_path=configured_log_path)
    # Ticket desk events always go to the app's configured log file (audit #10).
    if hasattr(phase2_desk, "log_path") and phase2_desk.log_path is None:
        phase2_desk.log_path = configured_log_path

    # Feature 7 runtime: enable real help-center search for web chat when available.
    # If search is not provided (normal app run), build it from env/config; if unavailable,
    # keep None so tests/offline runs still work and chat falls back safely.
    if search is None:
        try:
            from copilot.config import _pinecone_index_name, get_embeddings, get_vector_client
            from copilot.knowledge import HelpSearch

            search = HelpSearch(get_vector_client(), get_embeddings(), collection=_pinecone_index_name())
        except Exception:
            search = None
    customer_checkpointer = PersistentCheckpointer(runtime.repository, key="customer_agent")
    customer_agent_cache: dict[str, Any] = {}

    app = FastAPI(title="QuickBasket Support Copilot API", version="0.2.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[allowed_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.runtime = runtime
    app.state.store = phase1_store
    app.state.repository = runtime.repository
    app.state.desk = phase2_desk
    app.state.customers = customer_map

    def _bearer_token(authorization: str | None) -> str | None:
        if not authorization:
            return None
        if not authorization.lower().startswith("bearer "):
            return None
        token = authorization[7:].strip()
        return token or None

    def _get_session(token: str | None) -> dict[str, str] | None:
        if not token:
            return None
        repo = runtime.repository
        if hasattr(repo, "get_customer_session"):
            raw = repo.get_customer_session(token)
        else:
            return None
        if raw is None:
            return None
        return {"customer_id": str(raw["customer_id"]), "name": str(raw.get("name", ""))}

    def require_staff(authorization: str | None = Header(default=None)) -> None:
        if not staff_portal_configured:
            raise HTTPException(
                status_code=503,
                detail="Staff portal is not configured. Set STAFF_PORTAL_PASSWORD.",
            )
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing staff token")
        token = authorization.removeprefix("Bearer ").strip()
        repo = runtime.repository
        valid = False
        if hasattr(repo, "is_valid_staff_token"):
            valid = bool(repo.is_valid_staff_token(token))
        elif hasattr(repo, "staff_token_valid"):
            valid = bool(repo.staff_token_valid(token))
        elif hasattr(repo, "is_staff_token_valid"):
            valid = bool(repo.is_staff_token_valid(token))
        if not valid:
            raise HTTPException(status_code=401, detail="Invalid staff token")

    def require_customer(authorization: str | None = Header(default=None)) -> dict[str, str]:
        session = _get_session(_bearer_token(authorization))
        if session is None:
            raise HTTPException(status_code=401, detail="Invalid or missing customer token")
        return session

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        # Phase 2 contract: {"status":"ok"}. Keep Phase 1 portal key too.
        return {"status": "ok", "ok": True}

    @app.post("/api/staff/login")
    def staff_login(req: StaffLoginRequest) -> dict[str, Any]:
        if not staff_portal_configured:
            raise HTTPException(
                status_code=503,
                detail="Staff portal is not configured. Set STAFF_PORTAL_PASSWORD.",
            )
        now = _now()
        staff_key = "__staff__"
        if runtime.repository.is_login_locked(staff_key, now):
            log_event(configured_log_path, "rate_limited", level="WARNING", scope="staff_login")
            raise HTTPException(
                status_code=429,
                detail="Too many wrong staff password attempts. Please try again in 10 minutes.",
            )
        if req.password != configured_password:
            runtime.repository.record_failed_login(
                staff_key, now, _WINDOW_SECONDS, _MAX_FAILED_LOGINS
            )
            log_event(configured_log_path, "login", level="WARNING", ok=False, scope="staff")
            raise HTTPException(status_code=401, detail="Invalid password")
        runtime.repository.clear_failed_logins(staff_key)
        token = secrets.token_urlsafe(24)
        runtime.repository.create_staff_session(token)
        return {"ok": True, "token": token}

    @app.post("/api/staff/logout")
    def staff_logout(_staff: None = Depends(require_staff), authorization: str | None = Header(default=None)) -> dict[str, bool]:
        token = (authorization or "").removeprefix("Bearer ").strip()
        runtime.repository.delete_staff_session(token)
        return {"ok": True}

    @app.post("/api/login")
    def customer_login(req: CustomerLoginRequest) -> dict[str, Any]:
        customer_id = (req.customer_id or "").strip()
        now = _now()
        repo = runtime.repository
        # G16: 5 wrong logins for one customer ID in 10 minutes lock that ID for 10 minutes.
        if repo.is_login_locked(customer_id, now):
            log_event(configured_log_path, "rate_limited", level="WARNING", customer_id=customer_id or None)
            return JSONResponse(
                status_code=429,
                content=_error_detail("Too many wrong login attempts. Please try again in 10 minutes."),
            )
        ok = check_login(customer_map, customer_id, req.last4 or "")
        if not ok:
            if customer_id:
                repo.record_failed_login(customer_id, now, _WINDOW_SECONDS, _MAX_FAILED_LOGINS)
            log_event(
                configured_log_path,
                "login",
                level="WARNING",
                customer_id=customer_id or None,
                ok=False,
            )
            return JSONResponse(status_code=401, content=_error_detail("Wrong customer ID or digits."))
        repo.clear_failed_logins(customer_id)
        token = secrets.token_urlsafe(32)
        customer = customer_map[customer_id]
        name = str(customer.get("name", ""))
        repo.create_customer_session(token, customer_id, name)
        log_event(
            configured_log_path,
            "login",
            level="INFO",
            customer_id=customer_id,
            ok=True,
        )
        return {"token": token, "customer_id": customer_id, "name": name}

    @app.post("/api/logout")
    def customer_logout(_session: dict[str, str] = Depends(require_customer), authorization: str | None = Header(default=None)) -> dict[str, bool]:
        token = _bearer_token(authorization)
        if token:
            runtime.repository.delete_customer_session(token)
        return {"ok": True}

    def _phase2_rate_limit(
        customer_id: str,
        configured_log_path: str,
        message_limit: int,
        attempt_id: str | None = None,
    ) -> JSONResponse | None:
        """G15: at most message_limit customer chat messages in any 10-minute window."""
        now = _now()
        repo = runtime.repository
        if repo.count_recent_messages(customer_id, now, _WINDOW_SECONDS) >= message_limit:
            log_event(configured_log_path, "rate_limited", level="WARNING", customer_id=customer_id)
            return JSONResponse(
                status_code=429,
                content=_error_detail("Too many messages. Please wait a few minutes and try again."),
            )
        repo.record_message_time(customer_id, now, _WINDOW_SECONDS)
        if attempt_id:
            repo.create_chat_attempt(attempt_id, customer_id, now, _WINDOW_SECONDS)
        return None

    def _run_phase2_chat(
        req: CustomerChatRequest,
        session: dict[str, str],
        configured_log_path: str,
        message_limit: int,
        rate_checked: bool = False,
    ) -> dict[str, Any] | JSONResponse:
        """Run one guarded Phase 2 customer chat turn (A1-A12, G1-G7, G9, G13-G18)."""
        customer_id = session["customer_id"]
        if not rate_checked:
            limited = _phase2_rate_limit(customer_id, configured_log_path, message_limit)
            if limited is not None:
                return limited

        from copilot.customer_agent import build_customer_agent, chat_once
        from copilot.tickets import detect_handover

        active_desk = phase2_desk

        def _safe_create_ticket(
            customer_id: str, reason: str, summary: str, chat_summary: str = ""
        ) -> dict[str, Any] | None:
            """Create a ticket without letting desk failures crash chat (A11)."""
            if not hasattr(active_desk, "create"):
                return None
            try:
                created = active_desk.create(
                    customer_id=customer_id,
                    reason=reason,
                    summary=mask_pii(summary)[:200],
                    category="other",
                    order_id=None,
                    chat_summary=chat_summary,
                )
                if isinstance(created, dict) and created.get("ticket_id"):
                    return {
                        "ticket_id": str(created["ticket_id"]),
                        "status": str(created.get("status", "open")),
                    }
            except Exception as exc:  # noqa: BLE001
                log_event(
                    log_path,
                    "error",
                    level="ERROR",
                    customer_id=customer_id,
                    where="ticket_create",
                    error_type=type(exc).__name__,
                )
            return None

        # Build/reuse a customer agent so memory works across chat turns (A6).
        try:
            cache_key = str(active_desk.__class__.__name__)
            agent = customer_agent_cache.get(cache_key)
            if agent is None:
                agent = build_customer_agent(
                    model=runtime.model,
                    store=runtime.store,
                    desk=active_desk,
                    search=search,
                    customers=customer_map,
                    checkpointer=customer_checkpointer,
                    log_path=log_path,
                )
                customer_agent_cache[cache_key] = agent
        except Exception:
            agent = None

        # Detect handover before agent runs (T4 hook; minimal for Feature 5).
        handover_reason = detect_handover(req.message)
        created_ticket = (
            _safe_create_ticket(customer_id, handover_reason, req.message)
            if handover_reason is not None
            else None
        )

        try:
            if agent is None:
                raise RuntimeError("agent unavailable")
            result = chat_once(agent, customer_id, req.chat_id, req.message)
        except Exception as exc:  # noqa: BLE001
            log_event(
                log_path,
                "error",
                level="ERROR",
                customer_id=customer_id,
                chat_id=req.chat_id,
                where="customer_chat",
                error_type=type(exc).__name__,
            )
            ticket = _safe_create_ticket(
                customer_id, "tool_error", "Chat tool/help failure", req.message[:200]
            )
            reply = "Sorry, something went wrong on our side. I can connect you with our team if you need help."
            if ticket:
                reply = f"{reply} Ticket {ticket['ticket_id']} is {ticket['status']}. Our team replies within 24 hours."
            return {"chat_id": req.chat_id, "reply": reply, "sources": [], "ticket": ticket}

        reply = str(result.get("reply", ""))
        sources = list(result.get("sources") or [])
        ticket = result.get("ticket")
        if created_ticket and isinstance(created_ticket, dict) and created_ticket.get("ticket_id"):
            ticket = {"ticket_id": created_ticket["ticket_id"], "status": created_ticket.get("status", "open")}
        if ticket and isinstance(ticket, dict) and ticket.get("ticket_id"):
            marker = f"Ticket {ticket['ticket_id']}"
            if marker not in reply:
                reply = f"{reply.rstrip()} {marker} is {ticket.get('status', 'open')}. Our team replies within 24 hours.".strip()
            elif "Our team replies within 24 hours." not in reply:
                reply = f"{reply.rstrip()} Our team replies within 24 hours."
        log_event(
            log_path,
            "message_in",
            level="INFO",
            customer_id=customer_id,
            chat_id=req.chat_id,
            text=mask_pii(req.message),
        )
        log_event(
            log_path,
            "message_out",
            level="INFO",
            customer_id=customer_id,
            chat_id=req.chat_id,
            text=reply,
        )
        # Persist Phase 2 chat messages in DB so Vercel deployments keep records.
        try:
            thread_id = f"{customer_id}:{req.chat_id}"
            runtime.repository.add_message(thread_id, "user", req.message, status="active")
            runtime.repository.add_message(thread_id, "assistant", reply, status="active")
        except Exception:
            pass
        # Keep Phase 1/sh repository mirrors in sync with refunds issued by the customer agent.
        runtime.repository.sync_refunds(phase1_store.list_refunds())
        runtime.repository.sync_tickets(phase1_store.list_tickets())
        if ticket and isinstance(ticket, dict) and ticket.get("ticket_id") and handover_reason:
            log_event(log_path, "escalated", level="WARN", customer_id=customer_id, ticket_id=ticket["ticket_id"], reason=handover_reason)
        # T12 refund events from agent tool outputs
        messages = result.get("messages") if isinstance(result, dict) else []
        refund_logged = False
        for msg in (messages or []):
            name = getattr(msg, "name", "")
            content = getattr(msg, "content", "")
            if not isinstance(content, str):
                continue
            try:
                payload = json.loads(content)
            except Exception:
                continue
            if not isinstance(payload, dict):
                continue
            if name == "request_refund":
                outcome = payload.get("result")
                if outcome == "paid":
                    log_event(log_path, "refund_paid", level="INFO", customer_id=customer_id, order_id=None, refund_id=payload.get("refund_id"), amount=payload.get("amount"))
                    refund_logged = True
                elif outcome == "ticket" and payload.get("ticket_id"):
                    log_event(log_path, "refund_ticket", level="INFO", customer_id=customer_id, ticket_id=payload.get("ticket_id"), amount=payload.get("amount"))
                    refund_logged = True
            elif name == "create_ticket" and payload.get("ticket_id"):
                # already logged above as ticket_created; keep event for visibility
                pass
        return {"chat_id": req.chat_id, "reply": reply, "sources": sources, "ticket": ticket}

    @app.post("/api/chat")
    async def chat(
        request: Request,
        authorization: str | None = Header(default=None),
        x_attempt_id: str | None = Header(default=None, alias="X-Attempt-Id"),
    ) -> dict[str, Any]:
        token = _bearer_token(authorization)
        body = await request.json()
        is_phase2_shape = isinstance(body, dict) and "chat_id" in body and "role" not in body and "thread_id" not in body

        # Phase 2 customer chat contract: requires valid customer bearer token.
        if token or is_phase2_shape:
            session = _get_session(token)
            if session is None:
                raise HTTPException(status_code=401, detail="Invalid or missing customer token")
            try:
                req = CustomerChatRequest.model_validate(body if isinstance(body, dict) else {})
            except Exception as exc:
                raise HTTPException(status_code=422, detail="Invalid chat request") from exc
            rate_checked = bool(
                x_attempt_id
                and runtime.repository.consume_chat_attempt(x_attempt_id, session["customer_id"], _now())
            )
            return _run_phase2_chat(
                req, session, configured_log_path, message_limit, rate_checked=rate_checked
            )

        # Phase 1 portal chat behavior (no customer token, legacy payload).
        try:
            req = ChatRequest.model_validate(body)
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Invalid chat request") from exc
        try:
            return runtime.start_chat(req.message, req.thread_id)
        except Exception as exc:  # noqa: BLE001
            log_event(
                configured_log_path,
                "error",
                level="ERROR",
                where="portal_chat",
                error_type=type(exc).__name__,
            )
            raise HTTPException(status_code=500, detail="Chat error: unable to process request") from exc

    @app.post("/api/chat/stream", response_model=None)
    async def chat_stream(request: Request, authorization: str | None = Header(default=None)) -> Any:
        """Bonus B4: SSE progress then final screened/masked customer reply."""
        token = _bearer_token(authorization)
        session = _get_session(token)
        if session is None:
            return JSONResponse(status_code=401, content=_error_detail("Invalid or missing customer token"))
        try:
            body = await request.json()
            req = CustomerChatRequest.model_validate(body if isinstance(body, dict) else {})
        except Exception:
            return JSONResponse(status_code=422, content=_error_detail("Invalid chat request"))
        attempt_id = secrets.token_urlsafe(16)
        limited = _phase2_rate_limit(
            session["customer_id"], configured_log_path, message_limit, attempt_id=attempt_id
        )
        if limited is not None:
            return limited

        def event_stream():
            yield _sse_event(
                "step",
                {
                    "stage": "working",
                    "message": "Checking your question with our tools...",
                    "attempt_id": attempt_id,
                },
            )
            try:
                result = _run_phase2_chat(req, session, configured_log_path, message_limit, rate_checked=True)
            except Exception:  # noqa: BLE001
                result = None
            yield _sse_event("step", {"stage": "screening", "message": "Reviewing the reply before sending..."})
            if isinstance(result, dict):
                yield _sse_event("reply", result)
            else:
                yield _sse_event("error", {"message": "Sorry, something went wrong on our side. Please try again."})
            yield _sse_event("done", {})

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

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
    def logs(last: int = 50, _staff: None = Depends(require_staff)) -> dict[str, Any]:
        return {"items": _read_last_logs(log_path, max(1, min(last, 500)))}

    @app.get("/api/approvals")
    def approvals(_staff: None = Depends(require_staff)) -> dict[str, Any]:
        items = runtime.list_approvals()
        return {"approvals": items, "items": items}

    @app.get("/api/tickets")
    def tickets(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        token = _bearer_token(authorization)
        session = _get_session(token)
        if session is not None:
            if phase2_desk is not None and hasattr(phase2_desk, "for_customer"):
                items = phase2_desk.for_customer(session["customer_id"])
                return {"tickets": items}
            return {"tickets": []}
        # Phase 1 staff tickets endpoint.
        require_staff(authorization)
        items = runtime.list_tickets()
        return {"tickets": items, "items": items}

    @app.get("/api/refunds")
    def refunds(_staff: None = Depends(require_staff)) -> dict[str, Any]:
        items = runtime.list_refunds()
        return {"refunds": items, "items": items}

    @app.get("/api/orders/{order_id}")
    def order_detail(order_id: str, _staff: None = Depends(require_staff)) -> dict[str, Any]:
        order = runtime.get_order(order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        return order

    @app.get("/api/products")
    def products(q: str = "", _staff: None = Depends(require_staff)) -> dict[str, Any]:
        items = runtime.find_products(q)
        return {"products": items, "items": items}

    def _safe_customer_view(raw: dict[str, Any]) -> dict[str, Any]:
        """Return staff-safe customer fields (identity + linked orders, masked PII)."""
        return {
            "customer_id": str(raw.get("customer_id", "")),
            "name": str(raw.get("name", "")),
            "phone": _mask_phone(str(raw.get("phone", ""))),
            "area": str(raw.get("area", "")),
            "order_ids": [str(oid) for oid in (raw.get("order_ids") or [])],
        }

    @app.get("/api/staff/customers")
    def staff_customers(_staff: None = Depends(require_staff)) -> dict[str, Any]:
        items = sorted(
            (_safe_customer_view(v) for v in customer_map.values() if isinstance(v, dict)),
            key=lambda row: row["customer_id"],
        )
        return {"items": items}

    @app.get("/api/staff/customers/{customer_id}")
    def staff_customer_detail(
        customer_id: str, _staff: None = Depends(require_staff)
    ) -> dict[str, Any]:
        raw = customer_map.get(str(customer_id))
        if not isinstance(raw, dict):
            raise HTTPException(status_code=404, detail="Customer not found")
        customer = _safe_customer_view(raw)
        orders: list[dict[str, Any]] = []
        for order_id in customer["order_ids"]:
            order = runtime.get_order(str(order_id))
            if isinstance(order, dict):
                orders.append(order)
        tickets: list[dict[str, Any]] = []
        if phase2_desk is not None and hasattr(phase2_desk, "for_customer"):
            tickets = phase2_desk.for_customer(str(customer_id))
        # Only this customer's chat messages. Prefer DB (persists on Vercel), fall back to log.
        messages: list[dict[str, Any]] = []
        try:
            if hasattr(runtime.repository, "list_messages_for_customer"):
                messages = runtime.repository.list_messages_for_customer(str(customer_id), limit=200)
        except Exception:
            messages = []
        if not messages:
            rows = _read_last_logs(configured_log_path, 500)
            for row in rows:
                if str(row.get("customer_id", "")) != str(customer_id):
                    continue
                if row.get("event") not in {"message_in", "message_out"}:
                    continue
                messages.append(
                    {
                        "time": row.get("time"),
                        "event": row.get("event"),
                        "chat_id": row.get("chat_id"),
                        "text": row.get("text", ""),
                    }
                )
        messages = messages[-100:]
        return {"customer": customer, "orders": orders, "tickets": tickets, "messages": messages}
    # Bonus B3: Phase 2 staff ticket/refund endpoints (password-protected).
    def _require_phase2_desk() -> Any:
        if phase2_desk is None or not hasattr(phase2_desk, "open_tickets"):
            raise HTTPException(status_code=404, detail="Ticket desk unavailable")
        return phase2_desk

    @app.get("/api/staff/tickets")
    def staff_tickets(_staff: None = Depends(require_staff)) -> dict[str, Any]:
        if phase2_desk is None or not hasattr(phase2_desk, "open_tickets"):
            return {"tickets": []}
        return {"tickets": phase2_desk.open_tickets()}

    @app.get("/api/staff/tickets/{ticket_id}")
    def staff_ticket_detail(ticket_id: str, _staff: None = Depends(require_staff)) -> dict[str, Any]:
        row = _require_phase2_desk().get(ticket_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Ticket not found")
        return row

    @app.post("/api/staff/tickets/{ticket_id}/reply")
    def staff_ticket_reply(
        ticket_id: str,
        req: StaffTicketReplyRequest,
        _staff: None = Depends(require_staff),
    ) -> dict[str, Any]:
        result = _require_phase2_desk().reply(ticket_id, req.text.strip())
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=str(result.get("error", "Could not reply")))
        return result

    @app.post("/api/staff/tickets/{ticket_id}/status")
    def staff_ticket_status(
        ticket_id: str,
        req: StaffTicketStatusRequest,
        _staff: None = Depends(require_staff),
    ) -> dict[str, Any]:
        result = _require_phase2_desk().set_status(ticket_id, req.status.strip())
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=str(result.get("error", "Invalid status change")))
        return result

    @app.post("/api/staff/tickets/{ticket_id}/approve")
    def staff_ticket_approve(ticket_id: str, _staff: None = Depends(require_staff)) -> dict[str, Any]:
        from copilot.tickets import approve_refund_ticket

        result = approve_refund_ticket(_require_phase2_desk(), phase1_store, ticket_id)
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=str(result.get("error", "Could not approve refund")))
        runtime.repository.sync_refunds(phase1_store.list_refunds())
        runtime.repository.sync_tickets(phase1_store.list_tickets())
        return result

    @app.post("/api/staff/tickets/{ticket_id}/reject")
    def staff_ticket_reject(
        ticket_id: str,
        req: StaffTicketRejectRequest,
        _staff: None = Depends(require_staff),
    ) -> dict[str, Any]:
        from copilot.tickets import reject_refund_ticket

        reason = req.reason.strip()
        if not reason:
            raise HTTPException(status_code=400, detail="Reject reason is required")
        result = reject_refund_ticket(_require_phase2_desk(), ticket_id, reason)
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=str(result.get("error", "Could not reject ticket")))
        return result

    # Feature 7 (W1-W8): serve plain HTML/JS/CSS web chat from /web.
    # Mounted after API routes so /api/* keeps working.
    web_dir = Path(__file__).resolve().parent.parent / "web"
    if web_dir.exists():
        staff_page = web_dir / "staff.html"
        if staff_page.exists():

            @app.get("/staff", include_in_schema=False)
            def staff_page_view() -> FileResponse:
                """Serve the password-protected Phase 2 staff desk page (B3)."""
                return FileResponse(str(staff_page), media_type="text/html")

        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")

    return app
