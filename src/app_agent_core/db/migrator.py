"""Flyway 风格轻量迁移器：版本连续校验 + SHA-256 checksum + 事务内升序执行。"""

import hashlib
import re
import time
from pathlib import Path
from typing import Any

from app_agent_core.db.connection import Database

_SCRIPT_RE = re.compile(r"^V(\d+)__([a-z0-9_]+)\.sql$")

_SCHEMA_MIGRATIONS_DDL = {
    "sqlite": (
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, "
        "script_name TEXT NOT NULL, "
        "checksum TEXT NOT NULL, "
        "executed_at INTEGER NOT NULL)"
    ),
    "mysql": (
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INT PRIMARY KEY, "
        "script_name VARCHAR(255) NOT NULL, "
        "checksum VARCHAR(64) NOT NULL, "
        "executed_at BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
    ),
}


class MigrationError(Exception):
    """迁移失败（跳号、checksum 篡改、执行错误），必须阻断启动。"""


def _discover_scripts(migrations_dir: Path, dialect: str) -> list[tuple[int, Path]]:
    directory = migrations_dir / dialect
    if not directory.is_dir():
        raise MigrationError(f"迁移目录不存在: {directory}")
    scripts: list[tuple[int, Path]] = []
    for file in sorted(directory.iterdir()):
        if not file.is_file() or not file.name.endswith(".sql"):
            continue
        matched = _SCRIPT_RE.match(file.name)
        if not matched:
            raise MigrationError(f"脚本命名不符合 V<N>__<desc>.sql 规范: {file.name}")
        scripts.append((int(matched.group(1)), file))
    scripts.sort(key=lambda item: item[0])
    versions = [v for v, _ in scripts]
    if len(set(versions)) != len(versions):
        raise MigrationError(f"迁移版本号重复: {versions}")
    for expected, actual in enumerate(versions, start=1):
        if actual != expected:
            raise MigrationError(f"迁移版本号必须从 1 连续不跳号，发现: {versions}")
    return scripts


def _split_statements(sql_text: str) -> list[str]:
    """按分号切分语句（忽略注释行；本仓脚本不含存储过程/触发器）。"""
    lines = [ln for ln in sql_text.splitlines() if not ln.strip().startswith("--")]
    body = "\n".join(lines)
    return [stmt.strip() for stmt in body.split(";") if stmt.strip()]


def _execute(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
    if hasattr(conn, "execute"):
        return conn.execute(sql, params)
    cur = conn.cursor()
    cur.execute(sql, params)
    return cur


def _fetchall(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cursor = _execute(conn, sql, params)
    rows = cursor.fetchall()
    if hasattr(conn, "execute"):
        return [dict(r) for r in rows]
    return list(rows)


def run_migrations(db: Database, migrations_dir: Path) -> list[int]:
    """执行待跑迁移，返回本次 applied 版本号列表；任何失败抛 MigrationError。"""
    scripts = _discover_scripts(migrations_dir, db.dialect)
    ph = db.ph
    applied_now: list[int] = []
    with db.connect() as conn:
        _execute(conn, _SCHEMA_MIGRATIONS_DDL[db.dialect])
        executed = {
            row["version"]: row
            for row in _fetchall(
                conn, "SELECT version, script_name, checksum FROM schema_migrations"
            )
        }
        for version, path in scripts:
            content = path.read_text(encoding="utf-8")
            checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
            if version in executed:
                record = executed[version]
                if record["checksum"] != checksum or record["script_name"] != path.name:
                    raise MigrationError(
                        f"已执行脚本被篡改（checksum 不一致），阻断启动: {path.name}"
                    )
                continue
            try:
                for statement in _split_statements(content):
                    _execute(conn, statement)
                _execute(
                    conn,
                    "INSERT INTO schema_migrations (version, script_name, checksum, executed_at) "
                    f"VALUES ({ph}, {ph}, {ph}, {ph})",
                    (version, path.name, checksum, int(time.time() * 1000)),
                )
            except Exception as exc:
                raise MigrationError(f"迁移 V{version} 执行失败，回滚并阻断启动: {exc}") from exc
            applied_now.append(version)
    return applied_now
