"""方言解耦连接工厂：SQLite 强制 WAL/busy_timeout/foreign_keys，MySQL 连接池。"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote, urlparse

DbDialectName = Literal["sqlite", "mysql"]


class Database:
    """轻量连接工厂；每次 connect() 返回独立连接，事务由调用方或迁移器控制。"""

    def __init__(
        self,
        dialect: DbDialectName,
        sqlite_path: Path | str | None = None,
        mysql_dsn: str = "",
        pool_size: int = 5,
    ) -> None:
        self.dialect = dialect
        self._pool: list[Any] = []
        self._pool_size = pool_size
        if dialect == "sqlite":
            if not sqlite_path:
                raise ValueError("sqlite 方言必须提供数据库文件路径")
            self.sqlite_path: Path | None = Path(sqlite_path)
            self._mysql_params: dict[str, Any] = {}
        elif dialect == "mysql":
            if not mysql_dsn:
                raise ValueError("mysql 方言必须提供 DSN")
            self.sqlite_path = None
            self._mysql_params = self._parse_mysql_dsn(mysql_dsn)
        else:
            raise ValueError(f"不支持的方言: {dialect}")

    @staticmethod
    def _parse_mysql_dsn(dsn: str) -> dict[str, Any]:
        parsed = urlparse(dsn)
        if parsed.scheme not in ("mysql", "mysql+pymysql"):
            raise ValueError("MYSQL_DSN 须形如 mysql://user:pass@host:port/dbname")
        return {
            "host": parsed.hostname or "127.0.0.1",
            "port": parsed.port or 3306,
            "user": unquote(parsed.username or ""),
            "password": unquote(parsed.password or ""),
            "database": parsed.path.lstrip("/"),
            "charset": "utf8mb4",
            "autocommit": False,
        }

    def _connect_sqlite(self) -> sqlite3.Connection:
        assert self.sqlite_path is not None
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.sqlite_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        # 强制连接参数（全工作空间规范）
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _connect_mysql(self) -> Any:
        import pymysql  # server 可选依赖，client 环境不安装

        if self._pool:
            return self._pool.pop()
        return pymysql.connect(cursorclass=pymysql.cursors.DictCursor, **self._mysql_params)

    @contextmanager
    def connect(self) -> Iterator[Any]:
        """返回连接上下文；正常退出提交，异常回滚。SQLite 关闭，MySQL 归还池。"""
        conn = self._connect_sqlite() if self.dialect == "sqlite" else self._connect_mysql()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if self.dialect == "sqlite":
                conn.close()
            elif len(self._pool) < self._pool_size:
                self._pool.append(conn)
            else:
                conn.close()

    @property
    def ph(self) -> str:
        """单占位符（sqlite: ? / mysql: %s），业务层禁止写死方言语法。"""
        return "?" if self.dialect == "sqlite" else "%s"
