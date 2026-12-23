"""openai-agents 适配：Runner.run_streamed 事件映射与 RunState 审批恢复。"""

import asyncio
import contextlib
import json
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

from agents import (
    Agent,
    OpenAIChatCompletionsModel,
    Runner,
    RunState,
    set_tracing_disabled,
)
from agents.items import ItemHelpers
from openai import AsyncOpenAI
from openai.types.responses import ResponseTextDeltaEvent

from app_agent_core.config.settings import Settings
from app_agent_core.runtime.context import ContextMessage
from app_agent_core.runtime.errors import classify_model_error
from app_agent_core.runtime.protocol import RuntimeEvent

AGENT_NAME = "app-agent-core"
TRUNCATION_MARK = "...[truncated]"


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + TRUNCATION_MARK


def _context_to_input(
    context: Sequence[ContextMessage] | None, user_input: str
) -> Any:
    """把内部上下文消息转换为 SDK 可接受的输入列表。"""
    if not context:
        return user_input
    items: list[dict[str, Any]] = []
    for message in context:
        if message.role_type in ("user", "assistant", "system"):
            items.append({"role": message.role_type, "content": message.content})
    return items or user_input


def _build_agent(
    settings: Settings, tools: list[Any], mcp_servers: list[Any] | None = None
) -> Agent[Any]:
    """按配置装配 Agent；自定义端点走 OpenAIChatCompletionsModel。"""
    model: Any = settings.model_name or None
    if settings.model_base_url:
        set_tracing_disabled(True)
        client = AsyncOpenAI(
            api_key=settings.model_api_key or "placeholder",
            base_url=settings.model_base_url,
        )
        model = OpenAIChatCompletionsModel(
            model=settings.model_name or "default", openai_client=client
        )
    return Agent(
        name=AGENT_NAME,
        instructions=(
            "你是通用智能体核心助手，按用户指令使用工具完成任务。"
            "开始任务前先调用 list_skills 查看可用技能；存在适用技能时，"
            "调用 read_skill 阅读 SKILL.md，并按需读取 references 中的参考资料。"
            "涉及业务文件时必须通过已配置的业务工具读取，不得猜测文件正文。"
        ),
        model=model,
        tools=tools,
        mcp_servers=mcp_servers or [],
    )


class OpenAIExecutor:
    """封装 Runner.run_streamed；SDK 事件映射为内部 RuntimeEvent。"""

    def __init__(
        self,
        settings: Settings,
        tools: list[Any] | None = None,
        mcp_servers: list[Any] | None = None,
    ) -> None:
        self.settings = settings
        self.agent = _build_agent(settings, tools or [], mcp_servers)
        self._active_results: dict[str, Any] = {}

    def cancel(self, run_id: str) -> None:
        """按官方流式取消语义请求取消；实际清理由 _drain 的 finally 完成。"""
        result = self._active_results.get(run_id)
        if result is not None:
            result.cancel()

    async def _drain(self, result: Any, run_id: str) -> AsyncIterator[RuntimeEvent]:
        self._active_results[run_id] = result
        started = time.monotonic()
        try:
            async for event in result.stream_events():
                if event.type == "raw_response_event":
                    if isinstance(event.data, ResponseTextDeltaEvent) and event.data.delta:
                        yield RuntimeEvent("message", {"text": event.data.delta})
                elif event.type == "run_item_stream_event":
                    item = event.item
                    if item.type == "tool_call_item":
                        raw = getattr(item, "raw_item", None)
                        yield RuntimeEvent(
                            "tool_call",
                            {
                                "tool_name": getattr(raw, "name", "unknown"),
                                "arguments": getattr(raw, "arguments", ""),
                                "call_id": getattr(raw, "call_id", None),
                            },
                        )
                    elif item.type == "tool_call_output_item":
                        output = _truncate(
                            str(getattr(item, "output", "")), self.settings.max_tool_output_chars
                        )
                        yield RuntimeEvent(
                            "tool_result",
                            {
                                "output": output,
                                "is_error": False,
                                "duration_ms": int((time.monotonic() - started) * 1000),
                            },
                        )
                    elif item.type == "message_output_item":
                        text = ItemHelpers.text_message_output(item)
                        if text:
                            yield RuntimeEvent("message", {"text": text, "final": True})
        finally:
            self._active_results.pop(run_id, None)
            with contextlib.suppress(Exception):
                await result.stream_events().aclose()
        # 流耗尽后结算：中断 → approval；否则 done
        interruptions = result.interruptions
        if interruptions:
            state = result.to_state()
            for approval_item in interruptions:
                approval_id = approval_item.call_id or approval_item.name
                try:
                    arguments = json.loads(approval_item.arguments or "{}")
                except (TypeError, ValueError):
                    arguments = {"raw": approval_item.arguments}
                yield RuntimeEvent(
                    "approval",
                    {
                        "approval_id": approval_id,
                        "tool_name": approval_item.name,
                        "arguments": arguments,
                        "risk_level": "high",
                        "summary": f"工具 {approval_item.name} 请求人工审批",
                        "paused_state": state.to_string(),
                    },
                )
        else:
            yield RuntimeEvent("done", {"status": "completed"})

    async def run_stream(
        self,
        session_id: str,
        run_id: str,
        user_input: str,
        *,
        context: Sequence[ContextMessage] | None = None,
    ) -> AsyncIterator[RuntimeEvent]:
        yield RuntimeEvent("thinking", {"text": "开始规划任务"})
        attempts = 0
        tool_started = False
        while True:
            result = Runner.run_streamed(
                self.agent,
                _context_to_input(context, user_input),
                max_turns=self.settings.max_turns,
            )
            try:
                async for event in self._drain(result, run_id):
                    if event.event_type == "tool_call":
                        tool_started = True
                    yield event
                return
            except Exception as exc:
                error = classify_model_error(exc)
                if (
                    error.retryable
                    and not tool_started
                    and attempts < self.settings.model_max_retries
                ):
                    attempts += 1
                    await asyncio.sleep(
                        self.settings.model_retry_backoff_ms * (2 ** (attempts - 1)) / 1000
                    )
                    continue
                yield RuntimeEvent(
                    "error",
                    {"code": error.code, "message": error.message, "retryable": error.retryable},
                )
                return

    async def resume_stream(
        self,
        session_id: str,
        run_id: str,
        paused_state: str,
        decisions: dict[str, tuple[str, str]],
        *,
        context: Sequence[ContextMessage] | None = None,
    ) -> AsyncIterator[RuntimeEvent]:
        _ = context  # 恢复时以 RunState 内状态为准，不重复注入历史
        state = await RunState.from_string(self.agent, paused_state)
        for approval_item in state.get_interruptions():
            approval_id = approval_item.call_id or approval_item.name or "unknown"
            decision, reason = decisions.get(approval_id, ("reject", "未提供决策，默认拒绝"))
            if decision == "approve":
                state.approve(approval_item)
            else:
                state.reject(approval_item, rejection_message=reason or "用户拒绝执行")
        result = Runner.run_streamed(self.agent, state, max_turns=self.settings.max_turns)
        async for event in self._drain(result, run_id):
            yield event
