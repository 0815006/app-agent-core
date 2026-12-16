"""并发限流、运行预算与数据库健康检查测试。"""

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
from tests.conftest import make_settings

from app_agent_core.api.ratelimit import RunLimiter
from app_agent_core.main import create_app
from app_agent_core.runtime.budget import RunBudget, RunBudgetExceeded
from app_agent_core.runtime.protocol import RuntimeEvent

HEADERS = {"X-Agent-Token": "test-agent-token"}


def test_limiter_per_user_and_release() -> None:
    limiter = RunLimiter(per_user=2, global_limit=8)
    lease1 = limiter.try_acquire("u1")
    lease2 = limiter.try_acquire("u1")
    assert lease1 is not None and lease2 is not None
    assert limiter.try_acquire("u1") is None
    lease1.release()
    assert limiter.try_acquire("u1") is not None


def test_limiter_global() -> None:
    limiter = RunLimiter(per_user=10, global_limit=1)
    assert limiter.try_acquire("u1") is not None
    assert limiter.try_acquire("u2") is None


def test_budget_tool_calls() -> None:
    budget = RunBudget(max_tool_calls=2, timeout_sec=300)
    budget.consume_tool_call()
    budget.consume_tool_call()
    try:
        budget.consume_tool_call()
        raise AssertionError("应当抛出预算超限")
    except RunBudgetExceeded:
        pass


def test_health_db_ok(client_app: TestClient) -> None:
    resp = client_app.get("/health")
    assert resp.status_code == 200
    assert resp.json()["db"] == "ok"


def test_run_stream_concurrency_429(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "client", max_concurrent_runs_per_user=1)

    class SlowExecutor:
        def __init__(self, settings, tools=None, mcp_servers=None):
            pass

        async def run_stream(self, session_id, run_id, user_input, *, context=None):
            yield RuntimeEvent("thinking", {"text": "start"})
            await asyncio.sleep(0.2)
            yield RuntimeEvent("done", {"status": "completed"})

        async def resume_stream(self, *a, **k):
            yield RuntimeEvent("done", {"status": "completed"})

    with TestClient(create_app(settings, executor_factory=SlowExecutor)) as tc:
        session_id = tc.post("/api/v1/sessions", json={}, headers=HEADERS).json()["session_id"]
        import threading

        results = []

        def fire():
            r = tc.post(
                "/api/v1/runs/stream",
                json={"session_id": session_id, "input": "x"},
                headers=HEADERS,
            )
            results.append(r.status_code)

        t1 = threading.Thread(target=fire)
        t2 = threading.Thread(target=fire)
        t1.start()
        import time

        time.sleep(0.05)
        t2.start()
        t1.join()
        t2.join()
        assert 429 in results
