"""统一 SSE 信封与 HTTP 请求/响应模型。"""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app_agent_core.runtime.protocol import EventType


class SseEnvelope(BaseModel):
    """SSE data 公共信封（7 类事件共用）。"""

    session_id: str
    run_id: str
    seq_no: int
    timestamp: int = Field(description="UTC 毫秒时间戳")
    payload: dict[str, Any] = Field(default_factory=dict)


class ErrorPayload(BaseModel):
    code: str
    message: str
    retryable: bool = False


class ApprovalPayload(BaseModel):
    approval_id: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    risk_level: Literal["high", "medium"] = "high"
    summary: str = ""
    expires_at: int | None = None


class SessionCreateRequest(BaseModel):
    session_id: str | None = None
    workspace_key: str = ""


class SessionResponse(BaseModel):
    session_id: str
    user_id: str
    tenant_id: str
    runtime_mode: str
    workspace_key: str
    created_at: int


class RunStreamRequest(BaseModel):
    session_id: str
    input: str


class ApprovalRequest(BaseModel):
    approval_id: str
    decision: Literal["approve", "reject"]
    reason: str = ""


class HealthResponse(BaseModel):
    status: str
    runtime_mode: str
    version: str
    db: Literal["ok", "degraded"] = "ok"


class ResumeResponse(BaseModel):
    run_id: str
    session_id: str
    status: str
    seq_no: int
    pending_approvals: list[ApprovalPayload] = Field(default_factory=list)
    events: list[dict[str, Any]] = Field(default_factory=list)


__all__ = [
    "EventType",
    "SseEnvelope",
    "ErrorPayload",
    "ApprovalPayload",
    "SessionCreateRequest",
    "SessionResponse",
    "RunStreamRequest",
    "ApprovalRequest",
    "HealthResponse",
    "ResumeResponse",
]
