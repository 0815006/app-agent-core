"""配置化 HTTP Tool：端点白名单 + 超时 + 响应截断。"""

from dataclasses import dataclass, field
from typing import Any

import httpx

TRUNCATION_MARK = "...[truncated]"


@dataclass(frozen=True)
class HttpEndpointConfig:
    key: str
    method: str
    url: str
    headers_env: dict[str, str] = field(default_factory=dict)
    timeout_sec: int = 10
    max_response_chars: int = 8000


async def call_http_endpoint(
    config: HttpEndpointConfig | None,
    payload: dict[str, Any],
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    if config is None:
        raise ValueError("未知 HTTP 端点配置键，已拒绝")
    if config.method.upper() not in ("GET", "POST"):
        raise ValueError("HTTP Tool 仅允许 GET/POST")
    async with httpx.AsyncClient(transport=transport, timeout=config.timeout_sec) as client:
        if config.method.upper() == "GET":
            resp = await client.get(config.url, params=payload)
        else:
            resp = await client.post(config.url, json=payload)
    text = resp.text
    if len(text) > config.max_response_chars:
        text = text[: config.max_response_chars] + TRUNCATION_MARK
    return text
