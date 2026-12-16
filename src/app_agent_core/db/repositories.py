"""agent_session / agent_run / agent_message_step 最小仓储（含超长截断）。"""

import time
from typing import Any

from app_agent_core.db.connection import Database

TRUNCATION_MARK = "...[truncated]"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _rows(conn: Any, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    if hasattr(conn, "execute"):
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    cur = conn.cursor()
    cur.execute(sql, params)
    return list(cur.fetchall())


class AgentRepository:
    """业务中立的最小 CRUD；跨库仅以 session_id/run_id/user_id 逻辑关联。"""

    def __init__(self, db: Database, max_content_chars: int = 8000) -> None:
        self.db = db
        self.max_content_chars = max_content_chars

    def _truncate(self, content: str) -> str:
        if len(content) <= self.max_content_chars:
            return content
        return content[: self.max_content_chars] + TRUNCATION_MARK

    def create_session(
        self, session_id: str, user_id: str, tenant_id: str, runtime_mode: str, workspace_key: str
    ) -> None:
        now = _now_ms()
        ph = self.db.ph
        with self.db.connect() as conn:
            _rows(
                conn,
                "INSERT INTO agent_session (session_id, user_id, tenant_id, runtime_mode, "
                "workspace_key, created_at, updated_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (session_id, user_id, tenant_id, runtime_mode, workspace_key, now, now),
            )

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self.db.connect() as conn:
            rows = _rows(
                conn, f"SELECT * FROM agent_session WHERE session_id = {self.db.ph}", (session_id,)
            )
        return rows[0] if rows else None

    def create_run(self, run_id: str, session_id: str, user_id: str) -> None:
        ph = self.db.ph
        with self.db.connect() as conn:
            _rows(
                conn,
                "INSERT INTO agent_run (run_id, session_id, user_id, status, step_count, "
                "started_at) "
                f"VALUES ({ph}, {ph}, {ph}, 'running', 0, {ph})",
                (run_id, session_id, user_id, _now_ms()),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self.db.connect() as conn:
            rows = _rows(conn, f"SELECT * FROM agent_run WHERE run_id = {self.db.ph}", (run_id,))
        return rows[0] if rows else None

    def update_run_status(self, run_id: str, status: str) -> None:
        ph = self.db.ph
        finished = _now_ms() if status in ("completed", "failed", "cancelled") else None
        with self.db.connect() as conn:
            _rows(
                conn,
                f"UPDATE agent_run SET status = {ph}, finished_at = COALESCE({ph}, finished_at) "
                f"WHERE run_id = {ph}",
                (status, finished, run_id),
            )

    def save_paused_state(self, run_id: str, state_json: str | None) -> None:
        ph = self.db.ph
        with self.db.connect() as conn:
            _rows(
                conn,
                f"UPDATE agent_run SET paused_state_json = {ph} WHERE run_id = {ph}",
                (state_json, run_id),
            )

    def append_step(
        self,
        run_id: str,
        seq_no: int,
        role_type: str,
        event_type: str,
        content: str,
        latency_ms: int = 0,
    ) -> None:
        ph = self.db.ph
        with self.db.connect() as conn:
            _rows(
                conn,
                "INSERT INTO agent_message_step (run_id, seq_no, role_type, event_type, "
                "content_summary, latency_ms, created_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (
                    run_id,
                    seq_no,
                    role_type,
                    event_type,
                    self._truncate(content),
                    latency_ms,
                    _now_ms(),
                ),
            )
            _rows(
                conn,
                f"UPDATE agent_run SET step_count = {ph} WHERE run_id = {ph}",
                (seq_no, run_id),
            )

    def list_steps(self, run_id: str, after_seq_no: int = 0) -> list[dict[str, Any]]:
        ph = self.db.ph
        with self.db.connect() as conn:
            return _rows(
                conn,
                f"SELECT * FROM agent_message_step WHERE run_id = {ph} AND seq_no > {ph} "
                "ORDER BY seq_no ASC",
                (run_id, after_seq_no),
            )
