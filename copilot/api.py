"""FastAPI app for QuickBasket web portals and Phase 2 customer backend (A8-A12)."""

from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from copilot.customer_agent import check_login, load_customers
from copilot.db import InMemoryRepository, get_repository
from copilot.logs import log_event, summarize_logs
from copilot.runtime import Runtime
from copilot.safety import mask_pii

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
    configured_password = staff_password or os.getenv("STAFF_PASSWORD", "staff123")
    allowed_origin = frontend_origin or os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
    configured_log_path = str(log_path)

    # Phase 1 runtime (existing portal behavior).
    if repository is None:
        if db_path:
            repository = get_repository(f"sqlite:///{db_path}")
        else:
            repository = InMemoryRepository()
    from copilot.store import Store  # local import to avoid cycles

    phase1_store = store if store is not None else Store(data_dir=data_dir, today=today)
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
    customer_sessions: dict[str, dict[str, str]] = {}
    staff_sessions: set[str] = set()
    message_limit = _MAX_MESSAGES_PER_WINDOW if max_messages is None else int(max_messages)
    message_times: dict[str, list[float]] = {}
    failed_logins: dict[str, list[float]] = {}
    locked_until: dict[str, float] = {}
    phase2_desk = desk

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
    from langgraph.checkpoint.memory import InMemorySaver
    customer_checkpointer = InMemorySaver()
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
    app.state.customer_sessions = customer_sessions

    def _bearer_token(authorization: str | None) -> str | None:
        if not authorization:
            return None
        if not authorization.lower().startswith("bearer "):
            return None
        token = authorization[7:].strip()
        return token or None

    def require_staff(authorization: str | None = Header(default=None)) -> None:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing staff token")
        token = authorization.removeprefix("Bearer ").strip()
        repo = runtime.repository
        valid = False
        if hasattr(repo, "staff_token_valid"):
            valid = bool(repo.staff_token_valid(token))
        elif hasattr(repo, "is_staff_token_valid"):
            valid = bool(repo.is_staff_token_valid(token))
        else:
            valid = token in staff_sessions
        if not valid:
            raise HTTPException(status_code=401, detail="Invalid staff token")

    def require_customer(authorization: str | None = Header(default=None)) -> dict[str, str]:
        token = _bearer_token(authorization)
        session = customer_sessions.get(token or "")
        if session is None:
            raise HTTPException(status_code=401, detail="Invalid or missing customer token")
        return session

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        # Phase 2 contract: {"status":"ok"}. Keep Phase 1 portal key too.
        return {"status": "ok", "ok": True}

    @app.post("/api/staff/login")
    def staff_login(req: StaffLoginRequest) -> dict[str, Any]:
        if req.password != configured_password:
            raise HTTPException(status_code=401, detail="Invalid password")
        token = secrets.token_urlsafe(24)
        repo = runtime.repository
        if hasattr(repo, "create_staff_session"):
            repo.create_staff_session(token)
        else:
            staff_sessions.add(token)
        return {"ok": True, "token": token}

    @app.post("/api/staff/logout")
    def staff_logout(_staff: None = Depends(require_staff), authorization: str | None = Header(default=None)) -> dict[str, bool]:
        token = (authorization or "").removeprefix("Bearer ").strip()
        repo = runtime.repository
        if hasattr(repo, "delete_staff_session"):
            repo.delete_staff_session(token)
        else:
            staff_sessions.discard(token)
        return {"ok": True}

    @app.post("/api/login")
    def customer_login(req: CustomerLoginRequest) -> dict[str, Any]:
        customer_id = (req.customer_id or "").strip()
        now = _now()
        # G16: 5 wrong logins for one customer ID in 10 minutes lock that ID for 10 minutes.
        if locked_until.get(customer_id, 0.0) > now:
            log_event(configured_log_path, "rate_limited", level="WARNING", customer_id=customer_id or None)
            return JSONResponse(
                status_code=429,
                content=_error_detail("Too many wrong login attempts. Please try again in 10 minutes."),
            )
        ok = check_login(customer_map, customer_id, req.last4 or "")
        if not ok:
            if customer_id:
                recent = [t for t in failed_logins.get(customer_id, []) if now - t < _WINDOW_SECONDS]
                recent.append(now)
                failed_logins[customer_id] = recent
                if len(recent) >= _MAX_FAILED_LOGINS:
                    locked_until[customer_id] = now + _WINDOW_SECONDS
            log_event(
                configured_log_path,
                "login",
                level="WARNING",
                customer_id=customer_id or None,
                ok=False,
            )
            return JSONResponse(status_code=401, content=_error_detail("Wrong customer ID or digits."))
        failed_logins.pop(customer_id, None)
        token = secrets.token_urlsafe(32)
        customer = customer_map[customer_id]
        customer_sessions[token] = {"customer_id": customer_id, "name": str(customer.get("name", ""))}
        log_event(
            configured_log_path,
            "login",
            level="INFO",
            customer_id=customer_id,
            ok=True,
        )
        return {"token": token, "customer_id": customer_id, "name": str(customer.get("name", ""))}

    @app.post("/api/logout")
    def customer_logout(_session: dict[str, str] = Depends(require_customer), authorization: str | None = Header(default=None)) -> dict[str, bool]:
        token = _bearer_token(authorization)
        if token:
            customer_sessions.pop(token, None)
        return {"ok": True}

    def _phase2_rate_limit(
        customer_id: str, configured_log_path: str, message_limit: int
    ) -> JSONResponse | None:
        """G15: at most message_limit customer chat messages in any 10-minute window."""
        now = _now()
        recent = [t for t in message_times.get(customer_id, []) if now - t < _WINDOW_SECONDS]
        if len(recent) >= message_limit:
            log_event(configured_log_path, "rate_limited", level="WARNING", customer_id=customer_id)
            return JSONResponse(
                status_code=429,
                content=_error_detail("Too many messages. Please wait a few minutes and try again."),
            )
        recent.append(now)
        message_times[customer_id] = recent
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
        from copilot.tickets import TicketDesk, detect_handover

        active_desk = phase2_desk if phase2_desk is not None else TicketDesk(":memory:")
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
        created_ticket = None
        if handover_reason is not None and hasattr(active_desk, "create"):
            created_ticket = active_desk.create(
                customer_id=customer_id,
                reason=handover_reason,
                summary=req.message[:200],
                category="other",
                order_id=None,
                chat_summary="",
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
                error=str(exc)[:500],
            )
            ticket = None
            if hasattr(active_desk, "create"):
                t = active_desk.create(
                    customer_id=customer_id,
                    reason="tool_error",
                    summary="Chat tool/help failure",
                    category="other",
                    order_id=None,
                    chat_summary=req.message[:200],
                )
                if isinstance(t, dict) and t.get("ticket_id"):
                    ticket = {"ticket_id": t["ticket_id"], "status": t.get("status", "open")}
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
        if ticket and isinstance(ticket, dict) and ticket.get("ticket_id"):
            log_event(log_path, "ticket_created", level="INFO", customer_id=customer_id, ticket_id=ticket["ticket_id"], reason=handover_reason or "agent", priority="normal")
            if handover_reason:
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
    async def chat(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        token = _bearer_token(authorization)
        body = await request.json()
        is_phase2_shape = isinstance(body, dict) and "chat_id" in body and "role" not in body and "thread_id" not in body

        # Phase 2 customer chat contract: requires valid customer bearer token.
        if token or is_phase2_shape:
            session = customer_sessions.get(token or "")
            if session is None:
                raise HTTPException(status_code=401, detail="Invalid or missing customer token")
            try:
                req = CustomerChatRequest.model_validate(body if isinstance(body, dict) else {})
            except Exception as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return _run_phase2_chat(req, session, configured_log_path, message_limit)

        # Phase 1 portal chat behavior (no customer token, legacy payload).
        try:
            req = ChatRequest.model_validate(body)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            return runtime.start_chat(req.message, req.thread_id)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"Chat error: {exc}") from exc

    @app.post("/api/chat/stream", response_model=None)
    async def chat_stream(request: Request, authorization: str | None = Header(default=None)) -> Any:
        """Bonus B4: SSE progress then final screened/masked customer reply."""
        token = _bearer_token(authorization)
        session = customer_sessions.get(token or "")
        if session is None:
            return JSONResponse(status_code=401, content=_error_detail("Invalid or missing customer token"))
        try:
            body = await request.json()
            req = CustomerChatRequest.model_validate(body if isinstance(body, dict) else {})
        except Exception as exc:
            return JSONResponse(status_code=422, content=_error_detail(str(exc)))
        limited = _phase2_rate_limit(session["customer_id"], configured_log_path, message_limit)
        if limited is not None:
            return limited

        def event_stream():
            yield _sse_event("step", {"stage": "working", "message": "Checking your question with our tools..."})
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
        if token and token in customer_sessions:
            session = customer_sessions[token]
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
