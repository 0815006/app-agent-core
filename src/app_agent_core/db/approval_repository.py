"""agent_approval 仓储：审批项持久化、决策与过期。"""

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


class ApprovalRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(
        self,
        approval_id: str,
        run_id: str,
        session_id: str,
        user_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        risk_level: str,
        expires_at: int,
    ) -> None:
        ph = self.db.ph
        with self.db.connect() as conn:
            _rows(
                conn,
                "INSERT INTO agent_approval (approval_id, run_id, session_id, user_id, "
                "tool_name, arguments_json, risk_level, status, expires_at, created_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (
                    approval_id,
                    run_id,
                    session_id,
                    user_id,
                    tool_name,
                    json.dumps(arguments, ensure_ascii=False),
                    risk_level,
                    "pending",
                    expires_at,
                    _now_ms(),
                ),
            )

    def get(self, approval_id: str) -> dict[str, Any] | None:
        ph = self.db.ph
        with self.db.connect() as conn:
            rows = _rows(
                conn,
                f"SELECT * FROM agent_approval WHERE approval_id = {ph}",
                (approval_id,),
            )
        return rows[0] if rows else None

    def decide(self, approval_id: str, decision: str, reason: str) -> None:
        ph = self.db.ph
        status = "approved" if decision == "approve" else "rejected"
        with self.db.connect() as conn:
            _rows(
                conn,
                f"UPDATE agent_approval SET status = {ph}, decision_reason = {ph}, "
                f"decided_at = {ph} WHERE approval_id = {ph}",
                (status, reason, _now_ms(), approval_id),
            )

    def expire(self, approval_id: str) -> None:
        ph = self.db.ph
        with self.db.connect() as conn:
            _rows(
                conn,
                f"UPDATE agent_approval SET status = {ph}, decided_at = {ph} "
                f"WHERE approval_id = {ph}",
                ("expired", _now_ms(), approval_id),
            )

    def list_pending(self, run_id: str) -> list[dict[str, Any]]:
        ph = self.db.ph
        with self.db.connect() as conn:
            return _rows(
                conn,
                f"SELECT * FROM agent_approval WHERE run_id = {ph} AND status = {ph}",
                (run_id, "pending"),
            )

    def list_by_run(self, run_id: str) -> list[dict[str, Any]]:
        ph = self.db.ph
        with self.db.connect() as conn:
            return _rows(
                conn,
                f"SELECT * FROM agent_approval WHERE run_id = {ph} ORDER BY created_at ASC",
                (run_id,),
            )
