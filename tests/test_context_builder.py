"""多轮上下文持久化、预算摘要与用户隔离测试。"""

from pathlib import Path

from fastapi.testclient import TestClient
from tests.conftest import make_settings, scripted_executor

from app_agent_core.db.connection import Database
from app_agent_core.db.context_repository import ContextRepository
from app_agent_core.db.migrator import run_migrations
from app_agent_core.db.repositories import AgentRepository
from app_agent_core.main import create_app
from app_agent_core.runtime.context import ContextBuilder
from app_agent_core.runtime.protocol import RuntimeEvent

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


def _repo(tmp_path: Path) -> ContextRepository:
    db = Database(dialect="sqlite", sqlite_path=tmp_path / "agent_core_db.sqlite")
    run_migrations(db, MIGRATIONS_DIR)
    return ContextRepository(db)


def _seed_session(tmp_path: Path, session_id: str, run_id: str, user_id: str = "u1") -> None:
    db = Database(dialect="sqlite", sqlite_path=tmp_path / "agent_core_db.sqlite")
    repo = AgentRepository(db)
    repo.create_session(session_id, user_id, "t1", "client", "ws")
    repo.create_run(run_id, session_id, user_id)


def test_builder_first_turn_only_current_input(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    builder = ContextBuilder(repo, context_window_tokens=24000, summary_trigger_tokens=16000)
    messages = builder.build("sess_x", "你好")
    assert len(messages) == 1
    assert messages[0].role_type == "user"
    assert messages[0].content == "你好"


def test_builder_second_turn_carries_history(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _seed_session(tmp_path, "s1", "r1")
    repo.append_message("s1", "r1", "u1", "user", "第一问")
    repo.append_message("s1", "r1", "u1", "assistant", "第一答")
    builder = ContextBuilder(repo, context_window_tokens=24000, summary_trigger_tokens=16000)
    messages = builder.build("s1", "第二问")
    assert [(m.role_type, m.content) for m in messages] == [
        ("user", "第一问"),
        ("assistant", "第一答"),
        ("user", "第二问"),
    ]


def test_builder_summarizes_when_over_budget(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _seed_session(tmp_path, "s2", "r1")
    long_text = "x" * 8000
    repo.append_message("s2", "r1", "u1", "user", long_text)
    repo.append_message("s2", "r1", "u1", "assistant", long_text)
    builder = ContextBuilder(repo, context_window_tokens=5000, summary_trigger_tokens=2000)
    messages = builder.build("s2", "继续")
    assert messages[0].role_type == "system"
    assert messages[0].content.startswith("会话摘要：")
    assert messages[-1].content == "继续"
    assert repo.latest_summary("s2") is not None


def test_context_isolated_by_session(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _seed_session(tmp_path, "sa", "r1", "u1")
    _seed_session(tmp_path, "sb", "r2", "u2")
    repo.append_message("sa", "r1", "u1", "user", "用户A消息")
    repo.append_message("sb", "r2", "u2", "user", "用户B消息")
    builder = ContextBuilder(repo, context_window_tokens=24000, summary_trigger_tokens=16000)
    messages = builder.build("sa", "新问题")
    assert all("用户B" not in m.content for m in messages)


def test_run_persists_user_and_assistant_messages(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "client")
    script = [
        RuntimeEvent("message", {"text": "回答完成", "final": True}),
        RuntimeEvent("done", {"status": "completed"}),
    ]
    headers = {"X-Agent-Token": "test-agent-token"}
    with TestClient(create_app(settings, executor_factory=scripted_executor(script))) as tc:
        session_id = tc.post("/api/v1/sessions", json={}, headers=headers).json()["session_id"]
        resp = tc.post(
            "/api/v1/runs/stream",
            json={"session_id": session_id, "input": "用户输入"},
            headers=headers,
        )
        assert resp.status_code == 200
        db = Database(dialect="sqlite", sqlite_path=settings.agent_core_db_path)
        repo = ContextRepository(db)
        rows = repo.list_messages(session_id)
        contents = [(r["role_type"], r["content"]) for r in rows]
        assert ("user", "用户输入") in contents
        assert ("assistant", "回答完成") in contents
