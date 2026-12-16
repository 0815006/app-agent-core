"""双模式鉴权依赖：server 内部 Token + user 透传 / client 一次性 Token。"""

import hmac
from dataclasses import dataclass

from fastapi import HTTPException, Request

from app_agent_core.config.settings import Settings


@dataclass
class AuthContext:
    user_id: str
    tenant_id: str
    runtime_mode: str


def _token_matches(provided: str, expected: str) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.encode(), expected.encode())


async def require_auth(request: Request) -> AuthContext:
    settings: Settings = request.app.state.settings
    if settings.runtime_mode == "server":
        token = request.headers.get("X-Internal-Token", "")
        if not _token_matches(token, settings.internal_token):
            raise HTTPException(status_code=401, detail="内部 Token 缺失或不正确")
        user_id = request.headers.get("X-User-Id", "")
        if not user_id:
            raise HTTPException(status_code=403, detail="缺少 X-User-Id 用户归属标识")
        return AuthContext(
            user_id=user_id,
            tenant_id=request.headers.get("X-Tenant-Id", ""),
            runtime_mode="server",
        )
    # client 模式：X-Agent-Token 或 Authorization: Bearer
    token = request.headers.get("X-Agent-Token", "")
    if not token:
        authorization = request.headers.get("Authorization", "")
        if authorization.startswith("Bearer "):
            token = authorization.removeprefix("Bearer ")
    if not _token_matches(token, settings.agent_core_token):
        raise HTTPException(status_code=401, detail="AGENT_CORE_TOKEN 缺失或不正确")
    return AuthContext(user_id="local", tenant_id="local", runtime_mode="client")
