"""SSE 7 类事件契约、取消、审批暂停/恢复与 resume 补发测试（Mock 执行器）。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from tests.conftest import make_settings, scripted_executor

from app_agent_core.main import create_app
from app_agent_core.runtime.protocol import EVENT_TYPES, RuntimeEvent


def parse_sse(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in body.strip().split("\n\n"):
        lines = block.strip().splitlines()
        event_type = ""
        data = ""
        for line in lines:
            if line.startswith("event: "):
                event_type = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = line.removeprefix("data: ")
        if event_type:
            events.append((event_type, json.loads(data)))
    return events


def make_client(tmp_path: Path, script: list[RuntimeEvent]) -> TestClient:
    settings = make_settings(tmp_path, "client")
    app = create_app(settings, executor_factory=scripted_executor(script))
    return TestClient(app)


def create_session(tc: TestClient, headers: dict[str, str]) -> str:
    return tc.post("/api/v1/sessions", json={}, headers=headers).json()["session_id"]


def test_sse_envelope_and_event_types(tmp_path: Path, client_headers: dict[str, str]) -> None:
    script = [
        RuntimeEvent("thinking", {"text": "规划"}),
        RuntimeEvent("tool_call", {"tool_name": "t", "arguments": "{}"}),
        RuntimeEvent("tool_result", {"output": "ok"}),
        RuntimeEvent("message", {"text": "你好"}),
        RuntimeEvent("done", {"status": "completed"}),
    ]
    with make_client(tmp_path, script) as tc:
        session_id = create_session(tc, client_headers)
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "hi"},
            headers=client_headers,
        )
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        assert resp.headers["cache-control"] == "no-cache"
        assert resp.headers["x-accel-buffering"] == "no"
        events = parse_sse(resp.text)
        assert [t for t, _ in events] == [
            "thinking",
            "tool_call",
            "tool_result",
            "message",
            "done",
        ]
        for seq, (event_type, data) in enumerate(events, start=1):
            assert event_type in EVENT_TYPES
            assert data["session_id"] == session_id
            assert data["run_id"].startswith("run_")
            assert data["seq_no"] == seq
            assert isinstance(data["timestamp"], int)
            assert "payload" in data


def test_error_event_fields(tmp_path: Path, client_headers: dict[str, str]) -> None:
    script = [
        RuntimeEvent("error", {"code": "MODEL_ERROR", "message": "模型不可用", "retryable": True}),
    ]
    with make_client(tmp_path, script) as tc:
        session_id = create_session(tc, client_headers)
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "hi"},
            headers=client_headers,
        )
        events = parse_sse(resp.text)
        assert events[0][0] == "error"
        payload = events[0][1]["payload"]
        assert payload == {"code": "MODEL_ERROR", "message": "模型不可用", "retryable": True}


def test_approval_pause_approve_resume(tmp_path: Path, client_headers: dict[str, str]) -> None:
    script = [
        RuntimeEvent("thinking", {"text": "规划"}),
        RuntimeEvent(
            "approval",
            {
                "approval_id": "ap_1",
                "tool_name": "write_local_file",
                "arguments": {"path": "a.txt"},
                "risk_level": "high",
                "summary": "写文件需审批",
                "paused_state": "fake-state-json",
            },
        ),
    ]
    with make_client(tmp_path, script) as tc:
        session_id = create_session(tc, client_headers)
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "写文件"},
            headers=client_headers,
        )
        events = parse_sse(resp.text)
        assert events[-1][0] == "approval"
        run_id = events[-1][1]["run_id"]
        # 暂停后 resume 可查待审批项
        resume = tc.get(f"/api/v1/runs/{run_id}/resume", headers=client_headers).json()
        assert resume["status"] == "paused_approval"
        assert resume["pending_approvals"][0]["approval_id"] == "ap_1"
        # paused_state 不得泄漏到 SSE 载荷
        assert "paused_state" not in events[-1][1]["payload"]
        # 批准 → 恢复 SSE 流
        approved = tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_1", "decision": "approve"},
            headers=client_headers,
        )
        assert approved.status_code == 200
        resumed_events = parse_sse(approved.text)
        assert resumed_events[0][0] == "tool_result"
        # 恢复后 seq_no 延续递增
        assert resumed_events[0][1]["seq_no"] == events[-1][1]["seq_no"] + 1


def test_approval_reject_and_invalid_id(tmp_path: Path, client_headers: dict[str, str]) -> None:
    script = [
        RuntimeEvent(
            "approval",
            {
                "approval_id": "ap_2",
                "tool_name": "run_local_command",
                "arguments": {},
                "risk_level": "high",
                "summary": "执行命令需审批",
                "paused_state": "fake-state-json",
            },
        ),
    ]
    with make_client(tmp_path, script) as tc:
        session_id = create_session(tc, client_headers)
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "执行"},
            headers=client_headers,
        )
        run_id = parse_sse(resp.text)[-1][1]["run_id"]
        bad = tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_wrong", "decision": "approve"},
            headers=client_headers,
        )
        assert bad.status_code == 409
        rejected = tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_2", "decision": "reject", "reason": "不允许"},
            headers=client_headers,
        )
        assert rejected.status_code == 200
        assert "拒绝" in rejected.text


def test_cancel_updates_status(tmp_path: Path, client_headers: dict[str, str]) -> None:
    script = [
        RuntimeEvent(
            "approval",
            {
                "approval_id": "ap_3",
                "tool_name": "t",
                "arguments": {},
                "risk_level": "medium",
                "summary": "s",
                "paused_state": "state",
            },
        ),
    ]
    with make_client(tmp_path, script) as tc:
        session_id = create_session(tc, client_headers)
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "x"},
            headers=client_headers,
        )
        run_id = parse_sse(resp.text)[-1][1]["run_id"]
        cancelled = tc.post(f"/api/v1/runs/{run_id}/cancel", headers=client_headers)
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        resume = tc.get(f"/api/v1/runs/{run_id}/resume", headers=client_headers).json()
        assert resume["status"] == "cancelled"


def test_resume_after_seq_no_replay(tmp_path: Path, client_headers: dict[str, str]) -> None:
    script = [
        RuntimeEvent("thinking", {"text": "a"}),
        RuntimeEvent("message", {"text": "b"}),
        RuntimeEvent("done", {"status": "completed"}),
    ]
    with make_client(tmp_path, script) as tc:
        session_id = create_session(tc, client_headers)
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "x"},
            headers=client_headers,
        )
        events = parse_sse(resp.text)
        run_id = events[0][1]["run_id"]
        resume = tc.get(
            f"/api/v1/runs/{run_id}/resume?after_seq_no=1", headers=client_headers
        ).json()
        assert resume["status"] == "completed"
        assert [e["seq_no"] for e in resume["events"]] == [2, 3]
