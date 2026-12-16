"""agent_message / agent_context_summary 仓储：多轮上下文持久化。"""

import time
from typing import Any

from app_agent_core.db.connection import Database


def _now_ms() -> int:
    return int(time.time() * 1000)


def _rows(conn: Any, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    if hasattr(conn, "execute"):
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    cur = conn.cursor()
    cur.execute(sql, params)
    return list(cur.fetchall())


class ContextRepository:
    """会话消息与上下文摘要 CRUD；按 session_id 隔离，禁止跨会话读取。"""

    def __init__(self, db: Database) -> None:
        self.db = db

    def append_message(
        self,
        session_id: str,
        run_id: str,
        user_id: str,
        role_type: str,
        content: str,
        content_type: str = "text",
        tool_call_id: str | None = None,
    ) -> int:
        ph = self.db.ph
        with self.db.connect() as conn:
            _rows(
                conn,
                "INSERT INTO agent_message (session_id, run_id, user_id, role_type, "
                "content, content_type, tool_call_id, created_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (
                    session_id,
                    run_id,
                    user_id,
                    role_type,
                    content,
                    content_type,
                    tool_call_id,
                    _now_ms(),
                ),
            )
            if hasattr(conn, "execute"):
                cur = conn.execute("SELECT last_insert_rowid() AS id")
                return int(cur.fetchone()["id"])
            cur = conn.cursor()
            cur.execute("SELECT LAST_INSERT_ID() AS id")
            return int(cur.fetchone()["id"])

    def list_messages(self, session_id: str, limit: int = 200) -> list[dict[str, Any]]:
        ph = self.db.ph
        with self.db.connect() as conn:
            return _rows(
                conn,
                f"SELECT * FROM agent_message WHERE session_id = {ph} "
                f"ORDER BY id DESC LIMIT {ph}",
                (session_id, limit),
            )[::-1]

    def save_summary(
        self, session_id: str, summary: str, token_count: int, source_until_seq_no: int
    ) -> None:
        ph = self.db.ph
        with self.db.connect() as conn:
            _rows(
                conn,
                "INSERT INTO agent_context_summary (session_id, summary, token_count, "
                "source_until_seq_no, created_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph})",
                (session_id, summary, token_count, source_until_seq_no, _now_ms()),
            )

    def latest_summary(self, session_id: str) -> dict[str, Any] | None:
        ph = self.db.ph
        with self.db.connect() as conn:
            rows = _rows(
                conn,
                f"SELECT * FROM agent_context_summary WHERE session_id = {ph} "
                "ORDER BY id DESC LIMIT 1",
                (session_id,),
            )
        return rows[0] if rows else None

    def list_messages_after_id(self, session_id: str, after_id: int) -> list[dict[str, Any]]:
        ph = self.db.ph
        with self.db.connect() as conn:
            return _rows(
                conn,
                f"SELECT * FROM agent_message WHERE session_id = {ph} AND id > {ph} "
                "ORDER BY id ASC",
                (session_id, after_id),
            )
