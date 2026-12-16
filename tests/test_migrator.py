"""内置迁移器与 SQLite 连接参数测试。"""

import re
import shutil
import time
from pathlib import Path

import pytest

from app_agent_core.db.connection import Database
from app_agent_core.db.migrator import MigrationError, run_migrations
from app_agent_core.db.repositories import AgentRepository

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


@pytest.fixture()
def db(tmp_path: Path) -> Database:
    return Database(dialect="sqlite", sqlite_path=tmp_path / "agent_core_db.sqlite")


@pytest.fixture()
def migrations_copy(tmp_path: Path) -> Path:
    target = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS_DIR, target)
    return target


def test_first_migration_creates_tables(db: Database) -> None:
    applied = run_migrations(db, MIGRATIONS_DIR)
    assert applied == [1, 2, 3]
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    names = {r["name"] for r in rows}
    assert {"schema_migrations", "agent_session", "agent_run", "agent_message_step"} <= names


def test_repeat_migration_idempotent(db: Database) -> None:
    assert run_migrations(db, MIGRATIONS_DIR) == [1, 2, 3]
    assert run_migrations(db, MIGRATIONS_DIR) == []


def test_checksum_tamper_blocks(db: Database, migrations_copy: Path) -> None:
    run_migrations(db, migrations_copy)
    script = migrations_copy / "sqlite" / "V1__init_agent_core.sql"
    script.write_text(script.read_text(encoding="utf-8") + "\n-- tampered\n", encoding="utf-8")
    with pytest.raises(MigrationError, match="checksum"):
        run_migrations(db, migrations_copy)


def test_version_gap_detected(db: Database, migrations_copy: Path) -> None:
    sqlite_dir = migrations_copy / "sqlite"
    v1 = sqlite_dir / "V1__init_agent_core.sql"
    shutil.copyfile(v1, sqlite_dir / "V5__gap.sql")
    with pytest.raises(MigrationError, match="跳号|连续"):
        run_migrations(db, migrations_copy)


def test_sqlite_pragmas_enforced(db: Database) -> None:
    with db.connect() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_dialect_versions_aligned() -> None:
    def versions(dialect: str) -> list[int]:
        files = (MIGRATIONS_DIR / dialect).glob("V*__*.sql")
        return sorted(int(re.match(r"V(\d+)__", f.name).group(1)) for f in files)  # type: ignore[union-attr]

    assert versions("mysql") == versions("sqlite")
    assert versions("sqlite") == [1, 2, 3]


def test_migration_records_utc_ms(db: Database) -> None:
    before = int(time.time() * 1000)
    run_migrations(db, MIGRATIONS_DIR)
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM schema_migrations WHERE version=1").fetchone()
    assert row["executed_at"] >= before
    assert len(row["checksum"]) == 64
    assert row["script_name"] == "V1__init_agent_core.sql"


def test_repository_crud_and_truncation(db: Database) -> None:
    run_migrations(db, MIGRATIONS_DIR)
    repo = AgentRepository(db, max_content_chars=50)
    repo.create_session("sess_1", "u1", "t1", "client", "ws")
    assert repo.get_session("sess_1")["user_id"] == "u1"  # type: ignore[index]
    repo.create_run("run_1", "sess_1", "u1")
    repo.append_step("run_1", 1, "assistant", "message", "x" * 200, latency_ms=5)
    steps = repo.list_steps("run_1")
    assert len(steps) == 1
    assert len(steps[0]["content_summary"]) <= 70  # 截断 + 标记
    assert "truncated" in steps[0]["content_summary"]
    repo.save_paused_state("run_1", '{"k":1}')
    repo.update_run_status("run_1", "paused_approval")
    run = repo.get_run("run_1")
    assert run["status"] == "paused_approval"  # type: ignore[index]
    assert run["paused_state_json"] == '{"k":1}'  # type: ignore[index]
    assert repo.list_steps("run_1", after_seq_no=1) == []
