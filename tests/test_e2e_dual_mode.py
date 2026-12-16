"""双模式端到端冒烟：鉴权、多轮流式、审批恢复、resume 回放与重启恢复。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from tests.conftest import make_settings, scripted_executor

from app_agent_core.main import create_app
from app_agent_core.runtime.protocol import RuntimeEvent


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in body.strip().split("\n\n"):
        event_type = ""
        data = ""
        for line in block.strip().splitlines():
            if line.startswith("event: "):
                event_type = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = line.removeprefix("data: ")
        if event_type:
            events.append((event_type, json.loads(data)))
    return events


def test_client_full_lifecycle(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "client")
    headers = {"X-Agent-Token": "test-agent-token"}
    script = [
        RuntimeEvent("thinking", {"text": "规划"}),
        RuntimeEvent("tool_call", {"tool_name": "read_local_file", "arguments": "{}"}),
        RuntimeEvent("tool_result", {"output": "ok"}),
        RuntimeEvent("message", {"text": "完成", "final": True}),
        RuntimeEvent("done", {"status": "completed"}),
    ]
    with TestClient(create_app(settings, executor_factory=scripted_executor(script))) as tc:
        assert tc.get("/health").json()["db"] == "ok"
        session_id = tc.post("/api/v1/sessions", json={}, headers=headers).json()["session_id"]
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "第一轮"},
            headers=headers,
        )
        events = _parse_sse(resp.text)
        assert [t for t, _ in events] == [
            "thinking",
            "tool_call",
            "tool_result",
            "message",
            "done",
        ]
        run_id = events[0][1]["run_id"]
        resume = tc.get(
            f"/api/v1/runs/{run_id}/resume?after_seq_no=2", headers=headers
        ).json()
        assert [e["seq_no"] for e in resume["events"]] == [3, 4, 5]
        # 未授权访问拒绝
        assert tc.post("/api/v1/sessions", json={}).status_code == 401


def test_server_auth_and_approval_restart(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "server")
    headers = {
        "X-Internal-Token": "test-internal-token",
        "X-User-Id": "u-100",
        "X-Tenant-Id": "t-1",
    }
    script = [
        RuntimeEvent(
            "approval",
            {
                "approval_id": "ap_e2e",
                "tool_name": "http_business_tool",
                "arguments": {},
                "risk_level": "high",
                "summary": "需审批",
                "paused_state": "state-json",
            },
        )
    ]
    with TestClient(create_app(settings, executor_factory=scripted_executor(script))) as tc:
        session_id = tc.post("/api/v1/sessions", json={}, headers=headers).json()["session_id"]
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "调用"},
            headers=headers,
        )
        run_id = _parse_sse(resp.text)[-1][1]["run_id"]
    # 重启后仍可查询待审批
    with TestClient(create_app(settings, executor_factory=scripted_executor([]))) as tc2:
        resume = tc2.get(f"/api/v1/runs/{run_id}/resume", headers=headers).json()
        assert resume["status"] == "paused_approval"
        assert resume["pending_approvals"][0]["approval_id"] == "ap_e2e"
