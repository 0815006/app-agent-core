"""内部运行态事件与执行器 Protocol（对 api/ 屏蔽 SDK 类型）。"""

from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from app_agent_core.runtime.context import ContextMessage

EventType = Literal["thinking", "tool_call", "tool_result", "approval", "message", "error", "done"]

EVENT_TYPES: tuple[EventType, ...] = (
    "thinking",
    "tool_call",
    "tool_result",
    "approval",
    "message",
    "error",
    "done",
)

RunStatus = Literal["running", "paused_approval", "completed", "failed", "cancelled"]


@dataclass
class RuntimeEvent:
    """执行器产出的内部事件；payload 结构由 event_type 约定。"""

    event_type: EventType
    payload: dict[str, Any] = field(default_factory=dict)
    role_type: str = "assistant"


class AgentExecutor(Protocol):
    """执行器抽象：流式执行与审批恢复；实现不得向外泄漏 SDK 类型。"""

    def run_stream(
        self,
        session_id: str,
        run_id: str,
        user_input: str,
        *,
        context: Sequence["ContextMessage"] | None = None,
    ) -> AsyncIterator[RuntimeEvent]:
        """发起一次运行并产出内部事件流（含中断时的 approval 与终态事件）。"""
        ...

    def resume_stream(
        self,
        session_id: str,
        run_id: str,
        paused_state: str,
        decisions: dict[str, tuple[str, str]],
        *,
        context: Sequence["ContextMessage"] | None = None,
    ) -> AsyncIterator[RuntimeEvent]:
        """按审批决策恢复暂停的运行；decisions: approval_id -> (decision, reason)。"""
        ...


# 执行器工厂签名：settings + 工具列表 -> 执行器实例（测试可注入 Mock）
ExecutorFactory = Callable[..., AgentExecutor]
