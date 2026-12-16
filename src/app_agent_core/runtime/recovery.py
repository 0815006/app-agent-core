"""启动恢复与过期清理：中断运行标记失败，待审批运行保留可恢复。"""

import time
from typing import Any

from app_agent_core.db.connection import Database
from app_agent_core.db.repositories import AgentRepository
from app_agent_core.db.run_event_repository import RunEventRepository


def _rows(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    if hasattr(conn, "execute"):
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    cur = conn.cursor()
    cur.execute(sql, params)
    return list(cur.fetchall())


class RunRecoveryService:
    """进程重启时恢复运行视图；只恢复 paused_approval，running 标记失败。"""

    def __init__(self, db: Database, repo: AgentRepository, events: RunEventRepository) -> None:
        self.db = db
        self.repo = repo
        self.events = events

    def recover_on_startup(self) -> None:
        ph = self.db.ph
        with self.db.connect() as conn:
            running = _rows(
                conn,
                f"SELECT run_id, session_id FROM agent_run WHERE status = {ph}",
                ("running",),
            )
        for row in running:
            run_id = row["run_id"]
            self.repo.update_run_status(run_id, "failed")
            seq = self.events.max_seq_no(run_id) + 1
            self.events.append(
                run_id,
                seq,
                "error",
                {"code": "RUN_INTERRUPTED", "message": "进程重启导致运行中断", "retryable": True},
            )

    def purge_expired(self, retention_days: int) -> None:
        cutoff = int(time.time() * 1000) - retention_days * 86400 * 1000
        ph = self.db.ph
        with self.db.connect() as conn:
            old = _rows(
                conn,
                "SELECT run_id FROM agent_run "
                f"WHERE status IN ({ph}, {ph}, {ph}) AND finished_at IS NOT NULL "
                f"AND finished_at < {ph}",
                ("completed", "failed", "cancelled", cutoff),
            )
        self.events.delete_for_runs([row["run_id"] for row in old])
