"""执行器取消、错误分类、重试与输出截断测试。"""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from tests.conftest import make_settings

from app_agent_core.runtime.errors import classify_model_error
from app_agent_core.runtime.openai_executor import OpenAIExecutor
from app_agent_core.runtime.protocol import RuntimeEvent


class FakeStreamResult:
    def __init__(self, events: list[Any], error: Exception | None = None) -> None:
        self._events = events
        self._error = error
        self.cancelled = False
        self.interruptions: list[Any] = []

    async def stream_events(self):
        for event in self._events:
            yield event
        if self._error:
            raise self._error

    def to_state(self) -> Any:
        return SimpleNamespace(to_string=lambda: "state")

    def cancel(self) -> None:
        self.cancelled = True


class SlowStreamResult(FakeStreamResult):
    async def stream_events(self):
        await asyncio.sleep(3600)
        yield SimpleNamespace(type="raw_response_event", data=None)


async def collect(gen) -> list[RuntimeEvent]:
    return [e async for e in gen]


def test_classify_retryable_errors() -> None:
    assert classify_model_error(TimeoutError("t")).code == "MODEL_TIMEOUT"
    assert classify_model_error(TimeoutError("t")).retryable is True
    assert classify_model_error(ConnectionError("c")).code == "MODEL_UNAVAILABLE"
    assert classify_model_error(ValueError("bad")).code == "MODEL_INVALID_REQUEST"
    assert classify_model_error(ValueError("bad")).retryable is False


async def test_retry_then_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(tmp_path, "client", model_max_retries=2, model_retry_backoff_ms=1)
    executor = OpenAIExecutor(settings, tools=[])
    calls = {"n": 0}

    def fake_run(*a: Any, **k: Any) -> FakeStreamResult:
        calls["n"] += 1
        if calls["n"] == 1:
            return FakeStreamResult([], error=ConnectionError("down"))
        return FakeStreamResult([])

    monkeypatch.setattr(
        "app_agent_core.runtime.openai_executor.Runner.run_streamed",
        staticmethod(fake_run),
    )
    events = await collect(executor.run_stream("s", "r", "hi"))
    assert calls["n"] == 2
    assert events[-1].event_type == "done"


async def test_non_retryable_no_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(tmp_path, "client", model_max_retries=2, model_retry_backoff_ms=1)
    executor = OpenAIExecutor(settings, tools=[])
    calls = {"n": 0}

    def fake_run(*a: Any, **k: Any) -> FakeStreamResult:
        calls["n"] += 1
        return FakeStreamResult([], error=ValueError("bad request"))

    monkeypatch.setattr(
        "app_agent_core.runtime.openai_executor.Runner.run_streamed",
        staticmethod(fake_run),
    )
    events = await collect(executor.run_stream("s", "r", "hi"))
    assert calls["n"] == 1
    assert events[-1].event_type == "error"
    assert events[-1].payload["code"] == "MODEL_INVALID_REQUEST"


async def test_cancel_calls_result_cancel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    executor = OpenAIExecutor(make_settings(tmp_path, "client"), tools=[])
    fake = SlowStreamResult([])
    monkeypatch.setattr(
        "app_agent_core.runtime.openai_executor.Runner.run_streamed",
        staticmethod(lambda *a, **k: fake),
    )
    gen = executor.run_stream("s", "run_cancel", "hi")
    await gen.__anext__()
    pending = asyncio.ensure_future(gen.__anext__())
    await asyncio.sleep(0.05)
    executor.cancel("run_cancel")
    assert fake.cancelled is True
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending


async def test_tool_output_truncated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(tmp_path, "client", max_tool_output_chars=10)
    executor = OpenAIExecutor(settings, tools=[])
    events = [
        SimpleNamespace(
            type="run_item_stream_event",
            name="tool_output",
            item=SimpleNamespace(type="tool_call_output_item", output="x" * 100),
        )
    ]
    fake = FakeStreamResult(events)
    monkeypatch.setattr(
        "app_agent_core.runtime.openai_executor.Runner.run_streamed",
        staticmethod(lambda *a, **k: fake),
    )
    result = await collect(executor.run_stream("s", "r", "hi"))
    tool_results = [e for e in result if e.event_type == "tool_result"]
    assert len(tool_results[0].payload["output"]) <= 30
    assert "truncated" in tool_results[0].payload["output"]
