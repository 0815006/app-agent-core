"""V2/V3 双端迁移结构与版本对齐测试。"""

import re
from pathlib import Path

from app_agent_core.db.connection import Database
from app_agent_core.db.migrator import run_migrations

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


def test_v2_v3_tables_created(tmp_path: Path) -> None:
    db = Database(dialect="sqlite", sqlite_path=tmp_path / "agent_core_db.sqlite")
    assert run_migrations(db, MIGRATIONS_DIR) == [1, 2, 3]
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    names = {r["name"] for r in rows}
    assert {
        "agent_message",
        "agent_run_event",
        "agent_context_summary",
        "agent_approval",
        "agent_tool_execution",
        "agent_audit_log",
    } <= names


def test_v2_v3_columns_and_types(tmp_path: Path) -> None:
    db = Database(dialect="sqlite", sqlite_path=tmp_path / "agent_core_db.sqlite")
    run_migrations(db, MIGRATIONS_DIR)
    with db.connect() as conn:
        msg_cols = {r["name"]: r["type"] for r in conn.execute("PRAGMA table_info(agent_message)")}
        event_cols = {
            r["name"]: r["type"] for r in conn.execute("PRAGMA table_info(agent_run_event)")
        }
        approval_cols = {
            r["name"]: r["type"] for r in conn.execute("PRAGMA table_info(agent_approval)")
        }
    assert msg_cols["created_at"] == "INTEGER"
    assert msg_cols["id"] == "INTEGER"
    assert event_cols["payload_json"] == "TEXT"
    assert approval_cols["expires_at"] == "INTEGER"


def test_mysql_and_sqlite_versions_aligned() -> None:
    def versions(dialect: str) -> list[int]:
        files = (MIGRATIONS_DIR / dialect).glob("V*__*.sql")
        return sorted(int(re.match(r"V(\d+)__", f.name).group(1)) for f in files)  # type: ignore[union-attr]

    assert versions("mysql") == versions("sqlite") == [1, 2, 3]
