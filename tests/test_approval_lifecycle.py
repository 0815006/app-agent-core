"""审批闭环：多审批、幂等、冲突、过期与审计测试。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from tests.conftest import make_settings, scripted_executor

from app_agent_core.db.connection import Database
from app_agent_core.main import create_app
from app_agent_core.runtime.protocol import RuntimeEvent

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
HEADERS = {"X-Agent-Token": "test-agent-token"}


def _approval_event(approval_id: str, tool: str = "write_local_file") -> RuntimeEvent:
    return RuntimeEvent(
        "approval",
        {
            "approval_id": approval_id,
            "tool_name": tool,
            "arguments": {"path": "a.txt"},
            "risk_level": "high",
            "summary": "需要审批",
            "paused_state": "fake-state-json",
        },
    )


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


def _start_paused(tmp_path: Path, script: list[RuntimeEvent]) -> tuple[TestClient, str, str]:
    settings = make_settings(tmp_path, "client")
    tc = TestClient(create_app(settings, executor_factory=scripted_executor(script)))
    tc.__enter__()
    session_id = tc.post("/api/v1/sessions", json={}, headers=HEADERS).json()["session_id"]
    resp = tc.post(
        "/api/v1/runs/stream",
        json={"session_id": session_id, "input": "执行"},
        headers=HEADERS,
    )
    run_id = _parse_sse(resp.text)[-1][1]["run_id"]
    return tc, session_id, run_id


def test_multi_approval_pending_then_resume(tmp_path: Path) -> None:
    tc, _, run_id = _start_paused(tmp_path, [_approval_event("ap_a"), _approval_event("ap_b")])
    with tc:
        first = tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_a", "decision": "approve"},
            headers=HEADERS,
        )
        assert first.status_code == 202
        body = first.json()
        assert body["status"] == "paused_approval"
        assert "ap_b" in body["pending_approval_ids"]
        second = tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_b", "decision": "approve"},
            headers=HEADERS,
        )
        assert second.status_code == 200
        assert second.headers["content-type"].startswith("text/event-stream")


def test_idempotent_same_decision(tmp_path: Path) -> None:
    tc, _, run_id = _start_paused(tmp_path, [_approval_event("ap_x")])
    with tc:
        first = tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_x", "decision": "approve"},
            headers=HEADERS,
        )
        assert first.status_code == 200
        again = tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_x", "decision": "approve"},
            headers=HEADERS,
        )
        assert again.status_code == 200


def test_conflict_decision_409(tmp_path: Path) -> None:
    tc, _, run_id = _start_paused(tmp_path, [_approval_event("ap_c"), _approval_event("ap_d")])
    with tc:
        tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_c", "decision": "approve"},
            headers=HEADERS,
        )
        conflict = tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_c", "decision": "reject"},
            headers=HEADERS,
        )
        assert conflict.status_code == 409


def test_expired_approval_409(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "client", approval_ttl_sec=1)
    script = [_approval_event("ap_exp")]
    with TestClient(create_app(settings, executor_factory=scripted_executor(script))) as tc:
        session_id = tc.post("/api/v1/sessions", json={}, headers=HEADERS).json()["session_id"]
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "x"},
            headers=HEADERS,
        )
        run_id = _parse_sse(resp.text)[-1][1]["run_id"]
        db = Database(dialect="sqlite", sqlite_path=settings.agent_core_db_path)
        with db.connect() as conn:
            conn.execute(
                "UPDATE agent_approval SET expires_at = ? WHERE approval_id = ?",
                (1, "ap_exp"),
            )
        expired = tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_exp", "decision": "approve"},
            headers=HEADERS,
        )
        assert expired.status_code == 409


def test_approval_audit_recorded(tmp_path: Path) -> None:
    tc, _, run_id = _start_paused(tmp_path, [_approval_event("ap_audit")])
    with tc:
        tc.post(
            f"/api/v1/runs/{run_id}/approval",
            json={"approval_id": "ap_audit", "decision": "reject", "reason": "不允许"},
            headers=HEADERS,
        )
        db = Database(dialect="sqlite", sqlite_path=tmp_path / "agent_core_db.sqlite")
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_approval WHERE approval_id = ?", ("ap_audit",)
            ).fetchall()
            audit = conn.execute(
                "SELECT * FROM agent_audit_log WHERE action = ?", ("approval_decided",)
            ).fetchall()
        assert rows[0]["status"] == "rejected"
        assert rows[0]["decision_reason"] == "不允许"
        assert len(audit) >= 1
