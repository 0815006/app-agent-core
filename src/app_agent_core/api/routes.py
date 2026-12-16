"""/health、会话、流式运行、取消、审批回传与断线恢复路由。"""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.responses import StreamingResponse

from app_agent_core import __version__
from app_agent_core.api.auth import AuthContext, require_auth
from app_agent_core.api.schemas import (
    ApprovalPayload,
    ApprovalRequest,
    HealthResponse,
    ResumeResponse,
    RunStreamRequest,
    SessionCreateRequest,
    SessionResponse,
)
from app_agent_core.api.sse import sse_response
from app_agent_core.db.repositories import AgentRepository
from app_agent_core.runtime.manager import RunManager, RunRecord

router = APIRouter()
Auth = Annotated[AuthContext, Depends(require_auth)]


def _repo(request: Request) -> AgentRepository:
    return request.app.state.repo


def _manager(request: Request) -> RunManager:
    return request.app.state.manager


def _owned_run(request: Request, run_id: str, auth: AuthContext) -> RunRecord:
    record = _manager(request).load_record(run_id)
    if record is None or record.user_id != auth.user_id:
        raise HTTPException(status_code=404, detail="运行不存在或不属于当前用户")
    return record


@router.get("/health", response_model=None)
async def health(request: Request) -> HealthResponse | JSONResponse:
    settings = request.app.state.settings
    db = request.app.state.db
    db_ok = True
    try:
        with db.connect() as conn:
            if hasattr(conn, "execute"):
                conn.execute("SELECT 1")
            else:
                cur = conn.cursor()
                cur.execute("SELECT 1")
    except Exception:
        db_ok = False
    if not db_ok:
        return JSONResponse(
            status_code=503,
            content={
                "status": "degraded",
                "runtime_mode": settings.runtime_mode,
                "version": __version__,
                "db": "degraded",
            },
        )
    return HealthResponse(
        status="ok", runtime_mode=settings.runtime_mode, version=__version__, db="ok"
    )


@router.post("/api/v1/sessions", response_model=SessionResponse)
async def create_session(
    body: SessionCreateRequest, request: Request, auth: Auth
) -> SessionResponse:
    repo = _repo(request)
    settings = request.app.state.settings
    if body.session_id:
        existing = repo.get_session(body.session_id)
        if existing is not None:
            if existing["user_id"] != auth.user_id:
                raise HTTPException(status_code=403, detail="会话不属于当前用户")
            return SessionResponse(**existing)
        session_id = body.session_id
    else:
        session_id = f"sess_{uuid.uuid4().hex[:24]}"
    repo.create_session(
        session_id, auth.user_id, auth.tenant_id, settings.runtime_mode, body.workspace_key
    )
    created = repo.get_session(session_id)
    assert created is not None
    return SessionResponse(**created)


@router.post("/api/v1/runs/stream")
async def run_stream(body: RunStreamRequest, request: Request, auth: Auth) -> StreamingResponse:
    repo = _repo(request)
    session = repo.get_session(body.session_id)
    if session is None or session["user_id"] != auth.user_id:
        raise HTTPException(status_code=404, detail="会话不存在或不属于当前用户")
    manager = _manager(request)
    lease = manager.limiter.try_acquire(auth.user_id)
    if lease is None:
        raise HTTPException(
            status_code=429,
            detail="并发运行数已达上限",
            headers={"Retry-After": "1"},
        )
    record = manager.start_run(body.session_id, auth.user_id, body.input, lease=lease)
    return sse_response(_manager(request).stream_record(record))


@router.post("/api/v1/runs/{run_id}/cancel")
async def cancel_run(run_id: str, request: Request, auth: Auth) -> dict[str, Any]:
    record = _owned_run(request, run_id, auth)
    _manager(request).cancel(record)
    return {"run_id": run_id, "status": "cancelled"}


@router.post("/api/v1/runs/{run_id}/approval", response_model=None)
async def submit_approval(
    run_id: str, body: ApprovalRequest, request: Request, auth: Auth
) -> StreamingResponse | JSONResponse:
    record = _owned_run(request, run_id, auth)
    manager = _manager(request)
    outcome = manager.submit_approval(record, body.approval_id, body.decision, body.reason)
    if outcome.kind in ("not_found", "conflict", "expired"):
        detail = {
            "not_found": "审批项不存在或运行未处于待审批状态",
            "conflict": "同一审批项存在冲突决策",
            "expired": "审批已过期",
        }[outcome.kind]
        raise HTTPException(status_code=409, detail=detail)
    if outcome.kind == "pending":
        return JSONResponse(
            status_code=202,
            content={
                "run_id": run_id,
                "status": "paused_approval",
                "pending_approval_ids": outcome.pending_approval_ids or [],
            },
        )
    return sse_response(_approval_stream(manager, record, outcome))


async def _approval_stream(
    manager: RunManager, record: RunRecord, outcome: Any
) -> AsyncIterator[Any]:
    if outcome.kind == "idempotent":
        return
    manager._close_stream_if_terminal(record)
    async for envelope in manager.stream_record(record):
        yield envelope


@router.get("/api/v1/runs/{run_id}/resume", response_model=ResumeResponse)
async def resume_run(
    run_id: str, request: Request, auth: Auth, after_seq_no: int = 0
) -> ResumeResponse:
    record = _owned_run(request, run_id, auth)
    return ResumeResponse(
        run_id=record.run_id,
        session_id=record.session_id,
        status=record.status,
        seq_no=record.seq_no,
        pending_approvals=[ApprovalPayload(**p) for p in record.pending_approvals.values()],
        events=[
            {"event_type": e.event_type, **e.to_dict()}
            for e in _manager(request).events_after(record, after_seq_no)
        ],
    )
