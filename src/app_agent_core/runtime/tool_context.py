"""运行级工具上下文：通过 ContextVar 注入用户/租户/会话/运行归属。"""

from contextvars import ContextVar, Token
from dataclasses import dataclass


@dataclass(frozen=True)
class ToolContext:
    user_id: str
    tenant_id: str
    session_id: str
    run_id: str
    workspace_key: str


_current: ContextVar[ToolContext | None] = ContextVar("tool_context", default=None)


def set_tool_context(ctx: ToolContext) -> Token[ToolContext | None]:
    return _current.set(ctx)


def reset_tool_context(token: Token[ToolContext | None]) -> None:
    _current.reset(token)


def current_tool_context() -> ToolContext | None:
    return _current.get()
