"""脱敏、结构化日志与审计测试。"""

from pathlib import Path

from app_agent_core.db.connection import Database
from app_agent_core.db.migrator import run_migrations
from app_agent_core.observability.audit import AuditService
from app_agent_core.observability.metrics import MetricsRecorder
from app_agent_core.observability.redact import redact_mapping

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


def test_redact_nested_sensitive_keys() -> None:
    data = {
        "api_key": "sk-secret",
        "nested": {"token": "abc", "safe": "ok"},
        "list": [{"password": "p"}, {"value": 1}],
    }
    result = redact_mapping(data)
    assert result["api_key"] == "***"
    assert result["nested"]["token"] == "***"
    assert result["nested"]["safe"] == "ok"
    assert result["list"][0]["password"] == "***"
    assert result["list"][1]["value"] == 1


def test_metrics_counters() -> None:
    metrics = MetricsRecorder()
    metrics.inc_run_started()
    metrics.inc_run_finished()
    metrics.inc_tool_call()
    snapshot = metrics.snapshot()
    assert snapshot["run_started"] == 1
    assert snapshot["run_finished"] == 1
    assert snapshot["tool_call"] == 1


def test_audit_service_writes_redacted(tmp_path: Path) -> None:
    db = Database(dialect="sqlite", sqlite_path=tmp_path / "agent_core_db.sqlite")
    run_migrations(db, MIGRATIONS_DIR)
    service = AuditService(db)
    service.record(
        "tool_executed",
        user_id="u1",
        session_id="s1",
        run_id="r1",
        resource="write_local_file",
        detail={"api_key": "secret", "path": "a.txt"},
    )
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM agent_audit_log").fetchall()
    assert len(rows) == 1
    assert "secret" not in rows[0]["detail_json"]
    assert "***" in rows[0]["detail_json"]
