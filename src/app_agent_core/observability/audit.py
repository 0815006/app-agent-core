"""审计写入：参数/结果先脱敏再截断。"""

import json
import time
from typing import Any

from app_agent_core.db.connection import Database
from app_agent_core.observability.redact import redact_mapping


class AuditService:
    def __init__(self, db: Database, max_detail_chars: int = 4000) -> None:
        self.db = db
        self.max_detail_chars = max_detail_chars

    def record(
        self,
        action: str,
        *,
        user_id: str,
        session_id: str | None = None,
        run_id: str | None = None,
        resource: str = "",
        detail: dict[str, Any] | None = None,
    ) -> None:
        safe = redact_mapping(detail or {})
        text = json.dumps(safe, ensure_ascii=False)
        if len(text) > self.max_detail_chars:
            text = text[: self.max_detail_chars] + "...[truncated]"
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
                text,
                int(time.time() * 1000),
            )
            if hasattr(conn, "execute"):
                conn.execute(sql, params)
            else:
                cur = conn.cursor()
                cur.execute(sql, params)
