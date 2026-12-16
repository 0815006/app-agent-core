"""运行事件落库、增量回放与重启恢复测试。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from tests.conftest import make_settings, scripted_executor

from app_agent_core.db.connection import Database
from app_agent_core.db.migrator import run_migrations
from app_agent_core.db.repositories import AgentRepository
from app_agent_core.db.run_event_repository import RunEventRepository
from app_agent_core.main import create_app
from app_agent_core.runtime.protocol import RuntimeEvent
from app_agent_core.runtime.recovery import RunRecoveryService

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
HEADERS = {"X-Agent-Token": "test-agent-token"}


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


def test_events_persisted_and_replayed_from_db(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "client")
    script = [
        RuntimeEvent("thinking", {"text": "规划"}),
        RuntimeEvent("message", {"text": "完成", "final": True}),
        RuntimeEvent("done", {"status": "completed"}),
    ]
    with TestClient(create_app(settings, executor_factory=scripted_executor(script))) as tc:
        session_id = tc.post("/api/v1/sessions", json={}, headers=HEADERS).json()["session_id"]
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "x"},
            headers=HEADERS,
        )
        run_id = _parse_sse(resp.text)[0][1]["run_id"]
    # 模拟重启：新应用实例，内存无运行记录
    with TestClient(create_app(settings, executor_factory=scripted_executor([]))) as tc2:
        resume = tc2.get(
            f"/api/v1/runs/{run_id}/resume?after_seq_no=1", headers=HEADERS
        ).json()
        assert resume["status"] == "completed"
        assert [e["seq_no"] for e in resume["events"]] == [2, 3]


def test_restart_marks_running_failed(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "client")
    db = Database(dialect="sqlite", sqlite_path=settings.agent_core_db_path)
    run_migrations(db, MIGRATIONS_DIR)
    repo = AgentRepository(db)
    repo.create_session("sess_r", "local", "local", "client", "ws")
    repo.create_run("run_running", "sess_r", "local")
    service = RunRecoveryService(db, repo, RunEventRepository(db))
    service.recover_on_startup()
    run = repo.get_run("run_running")
    assert run is not None and run["status"] == "failed"
    events = RunEventRepository(db).list_after("run_running", 0)
    assert any(e["event_type"] == "error" for e in events)
    payload = json.loads(events[-1]["payload_json"])
    assert payload["code"] == "RUN_INTERRUPTED"


def test_restart_keeps_paused_approval(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "client")
    db = Database(dialect="sqlite", sqlite_path=settings.agent_core_db_path)
    run_migrations(db, MIGRATIONS_DIR)
    repo = AgentRepository(db)
    repo.create_session("sess_p", "local", "local", "client", "ws")
    repo.create_run("run_paused", "sess_p", "local")
    repo.update_run_status("run_paused", "paused_approval")
    repo.save_paused_state("run_paused", "fake-state")
    service = RunRecoveryService(db, repo, RunEventRepository(db))
    service.recover_on_startup()
    run = repo.get_run("run_paused")
    assert run is not None and run["status"] == "paused_approval"


def test_purge_only_terminal_old_runs(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "client")
    db = Database(dialect="sqlite", sqlite_path=settings.agent_core_db_path)
    run_migrations(db, MIGRATIONS_DIR)
    repo = AgentRepository(db)
    events = RunEventRepository(db)
    repo.create_session("sess_c", "local", "local", "client", "ws")
    repo.create_run("run_old", "sess_c", "local")
    repo.update_run_status("run_old", "completed")
    events.append("run_old", 1, "done", {"status": "completed"})
    repo.create_run("run_live", "sess_c", "local")
    events.append("run_live", 1, "thinking", {"text": "x"})
    # 把 run_old 的 finished_at 改成很久以前
    with db.connect() as conn:
        conn.execute(
            "UPDATE agent_run SET finished_at = ? WHERE run_id = ?", (1, "run_old")
        )
    service = RunRecoveryService(db, repo, events)
    service.purge_expired(retention_days=30)
    assert events.list_after("run_old", 0) == []
    assert len(events.list_after("run_live", 0)) == 1
