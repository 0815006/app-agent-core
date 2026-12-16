"""OpenAIExecutor 假替身事件映射与中断恢复单测（不触网）。"""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from tests.conftest import make_settings

from app_agent_core.runtime.openai_executor import OpenAIExecutor
from app_agent_core.runtime.protocol import RuntimeEvent


class FakeStreamResult:
    """模拟 RunResultStreaming：stream_events / interruptions / to_state / cancel。"""

    def __init__(self, events: list[Any], interruptions: list[Any] | None = None) -> None:
        self._events = events
        self.interruptions = interruptions or []
        self.cancelled = False

    async def stream_events(self):
        for event in self._events:
            yield event

    def to_state(self) -> Any:
        return SimpleNamespace(to_string=lambda: "serialized-state")

    def cancel(self) -> None:
        self.cancelled = True


async def collect(gen) -> list[RuntimeEvent]:
    return [e async for e in gen]


@pytest.fixture()
def executor(tmp_path: Path) -> OpenAIExecutor:
    return OpenAIExecutor(make_settings(tmp_path, "client"), tools=[])


async def test_text_delta_and_tool_mapping(
    executor: OpenAIExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openai.types.responses import ResponseTextDeltaEvent

    delta = ResponseTextDeltaEvent(
        type="response.output_text.delta",
        content_index=0,
        item_id="item_1",
        output_index=0,
        delta="你好",
        logprobs=[],
        sequence_number=1,
    )
    events = [
        SimpleNamespace(type="raw_response_event", data=delta),
        SimpleNamespace(
            type="run_item_stream_event",
            name="tool_called",
            item=SimpleNamespace(
                type="tool_call_item",
                raw_item=SimpleNamespace(name="read_local_file", arguments='{"path":"a"}'),
            ),
        ),
        SimpleNamespace(
            type="run_item_stream_event",
            name="tool_output",
            item=SimpleNamespace(type="tool_call_output_item", output="file-content"),
        ),
    ]
    fake = FakeStreamResult(events)
    monkeypatch.setattr(
        "app_agent_core.runtime.openai_executor.Runner.run_streamed",
        staticmethod(lambda *a, **k: fake),
    )
    result = await collect(executor.run_stream("sess_x", "run_x", "hi"))
    types = [e.event_type for e in result]
    assert types == ["thinking", "message", "tool_call", "tool_result", "done"]
    assert result[1].payload["text"] == "你好"
    assert result[2].payload["tool_name"] == "read_local_file"
    assert result[3].payload["output"] == "file-content"
    assert result[-1].payload["status"] == "completed"


async def test_interruption_emits_approval_with_state(
    executor: OpenAIExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    approval_item = SimpleNamespace(
        call_id="call_1",
        name="write_local_file",
        arguments='{"path":"a.txt","content":"x"}',
    )
    fake = FakeStreamResult([], interruptions=[approval_item])
    monkeypatch.setattr(
        "app_agent_core.runtime.openai_executor.Runner.run_streamed",
        staticmethod(lambda *a, **k: fake),
    )
    result = await collect(executor.run_stream("sess_x", "run_x", "写文件"))
    approvals = [e for e in result if e.event_type == "approval"]
    assert len(approvals) == 1
    payload = approvals[0].payload
    assert payload["approval_id"] == "call_1"
    assert payload["tool_name"] == "write_local_file"
    assert payload["arguments"] == {"path": "a.txt", "content": "x"}
    assert payload["paused_state"] == "serialized-state"
    assert not any(e.event_type == "done" for e in result)


async def test_resume_approve_and_reject(
    executor: OpenAIExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agents import RunState

    item = SimpleNamespace(call_id="call_1", name="write_local_file")
    decisions_log: list[str] = []
    fake_state = SimpleNamespace(
        get_interruptions=lambda: [item],
        approve=lambda it, **k: decisions_log.append("approve"),
        reject=lambda it, **k: decisions_log.append("reject"),
    )

    async def fake_from_string(agent, state_string, **kwargs):
        assert state_string == "serialized-state"
        return fake_state

    monkeypatch.setattr(RunState, "from_string", staticmethod(fake_from_string))
    fake = FakeStreamResult([])
    monkeypatch.setattr(
        "app_agent_core.runtime.openai_executor.Runner.run_streamed",
        staticmethod(lambda *a, **k: fake),
    )
    await collect(executor.resume_stream("s", "r", "serialized-state", {"call_1": ("approve", "")}))
    assert decisions_log == ["approve"]
    await collect(
        executor.resume_stream("s", "r", "serialized-state", {"call_1": ("reject", "危险")})
    )
    assert decisions_log == ["approve", "reject"]
    # 未提供决策的审批项默认拒绝（fail-closed）
    await collect(executor.resume_stream("s", "r", "serialized-state", {}))
    assert decisions_log[-1] == "reject"
