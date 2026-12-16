"""结构化 JSON 日志：只记录事件元数据，不记录消息正文。"""

import json
import logging
import time
from typing import Any

logger = logging.getLogger("app_agent_core")


def log_event(
    event: str,
    *,
    user_id: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
    **fields: Any,
) -> None:
    record = {
        "ts": int(time.time() * 1000),
        "event": event,
        "user_id": user_id,
        "session_id": session_id,
        "run_id": run_id,
        **fields,
    }
    logger.info(json.dumps(record, ensure_ascii=False, default=str))
