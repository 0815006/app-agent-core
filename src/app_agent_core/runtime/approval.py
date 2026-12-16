"""审批协调器：多审批项、幂等、冲突、过期与审计。"""

import json
import time
from dataclasses import dataclass
from typing import Any

from app_agent_core.db.approval_repository import ApprovalRepository
from app_agent_core.db.connection import Database


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class ApprovalOutcome:
    kind: str  # pending | resume | idempotent | conflict | expired | not_found
    decisions: dict[str, tuple[str, str]] | None = None
    pending_approval_ids: list[str] | None = None


class ApprovalCoordinator:
    """审批决策的唯一入口；所有状态变更落库并写审计。"""

    def __init__(self, db: Database, repo: ApprovalRepository, ttl_sec: int) -> None:
        self.db = db
        self.repo = repo
        self.ttl_sec = ttl_sec

    def register(
        self,
        approval_id: str,
        run_id: str,
        session_id: str,
        user_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        risk_level: str,
    ) -> int:
        expires_at = _now_ms() + self.ttl_sec * 1000
        self.repo.create(
            approval_id, run_id, session_id, user_id, tool_name, arguments, risk_level, expires_at
        )
        return expires_at

    def submit(
        self, user_id: str, run_id: str, approval_id: str, decision: str, reason: str
    ) -> ApprovalOutcome:
        row = self.repo.get(approval_id)
        if row is None or row["run_id"] != run_id or row["user_id"] != user_id:
            return ApprovalOutcome("not_found")
        status = row["status"]
        if status in ("approved", "rejected"):
            expected = "approve" if status == "approved" else "reject"
            if decision == expected:
                return ApprovalOutcome("idempotent")
            return ApprovalOutcome("conflict")
        if status == "expired" or int(row["expires_at"]) < _now_ms():
            self.repo.expire(approval_id)
            self._audit(user_id, run_id, row["session_id"], "approval_expired", approval_id, {})
            return ApprovalOutcome("expired")
        self.repo.decide(approval_id, decision, reason)
        self._audit(
            user_id,
            run_id,
            row["session_id"],
            "approval_decided",
            approval_id,
            {"decision": decision, "reason": reason, "tool_name": row["tool_name"]},
        )
        pending = self.repo.list_pending(run_id)
        if pending:
            return ApprovalOutcome(
                "pending", pending_approval_ids=[p["approval_id"] for p in pending]
            )
        decided = self.repo.list_by_run(run_id)
        decisions: dict[str, tuple[str, str]] = {}
        for item in decided:
            if item["status"] in ("approved", "rejected"):
                d = "approve" if item["status"] == "approved" else "reject"
                decisions[item["approval_id"]] = (d, item.get("decision_reason") or "")
        return ApprovalOutcome("resume", decisions=decisions)

    def _audit(
        self,
        user_id: str,
        run_id: str,
        session_id: str,
        action: str,
        resource: str,
        detail: dict[str, Any],
    ) -> None:
        ph = self.db.ph
        with self.db.connect() as conn:
            sql = (
                "INSERT INTO agent_audit_log "
                "(user_id, session_id, run_id, action, resource, detail_json, created_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})"
            )
            params = (
                user_id,
                session_id,
                run_id,
                action,
                resource,
                json.dumps(detail, ensure_ascii=False),
                _now_ms(),
            )
            if hasattr(conn, "execute"):
                conn.execute(sql, params)
            else:
                cur = conn.cursor()
                cur.execute(sql, params)
