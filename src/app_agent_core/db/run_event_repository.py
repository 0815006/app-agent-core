"""agent_run_event 仓储：完整事件追加与增量回放。"""

import json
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


class RunEventRepository:
    """运行事件唯一事实来源；(run_id, seq_no) 唯一。"""

    def __init__(self, db: Database) -> None:
        self.db = db

    def append(self, run_id: str, seq_no: int, event_type: str, payload: dict[str, Any]) -> None:
        ph = self.db.ph
        with self.db.connect() as conn:
            _rows(
                conn,
                "INSERT INTO agent_run_event "
                "(run_id, seq_no, event_type, payload_json, created_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph})",
                (run_id, seq_no, event_type, json.dumps(payload, ensure_ascii=False), _now_ms()),
            )

    def list_after(self, run_id: str, after_seq_no: int = 0) -> list[dict[str, Any]]:
        ph = self.db.ph
        with self.db.connect() as conn:
            return _rows(
                conn,
                f"SELECT * FROM agent_run_event WHERE run_id = {ph} AND seq_no > {ph} "
                "ORDER BY seq_no ASC",
                (run_id, after_seq_no),
            )

    def max_seq_no(self, run_id: str) -> int:
        ph = self.db.ph
        with self.db.connect() as conn:
            rows = _rows(
                conn,
                f"SELECT COALESCE(MAX(seq_no), 0) AS max_seq FROM agent_run_event "
                f"WHERE run_id = {ph}",
                (run_id,),
            )
        return int(rows[0]["max_seq"]) if rows else 0

    def delete_for_runs(self, run_ids: list[str]) -> None:
        if not run_ids:
            return
        ph = self.db.ph
        placeholders = ", ".join([ph] * len(run_ids))
        with self.db.connect() as conn:
            _rows(
                conn,
                f"DELETE FROM agent_run_event WHERE run_id IN ({placeholders})",
                tuple(run_ids),
            )
