"""server 模式工具测试：只读隔离与配置化 HTTP Tool。"""

import json
from pathlib import Path

import httpx
import pytest

from app_agent_core.runtime.tool_context import ToolContext
from app_agent_core.tools.http_tool import HttpEndpointConfig, call_http_endpoint
from app_agent_core.tools.path_guard import PathGuardError, resolve_scoped_path


def test_scoped_path_isolates_users(tmp_path: Path) -> None:
    roots = [tmp_path / "ws"]
    roots[0].mkdir()
    ctx_a = ToolContext("u1", "t1", "s1", "r1", "ws")
    ctx_b = ToolContext("u2", "t1", "s2", "r2", "ws")
    path_a = resolve_scoped_path("a.txt", roots, ctx_a)
    path_b = resolve_scoped_path("a.txt", roots, ctx_b)
    assert path_a != path_b
    assert "u1" in str(path_a)
    with pytest.raises(PathGuardError):
        resolve_scoped_path("../../etc/passwd", roots, ctx_a)


async def test_http_endpoint_allowlist_and_mock() -> None:
    config = HttpEndpointConfig(
        key="demo",
        method="POST",
        url="https://example.invalid/api",
        headers_env={},
        timeout_sec=5,
        max_response_chars=100,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    result = await call_http_endpoint(config, {"q": "1"}, transport=transport)
    assert json.loads(result)["ok"] is True


async def test_http_unknown_endpoint_rejected() -> None:
    with pytest.raises(ValueError):
        await call_http_endpoint(None, {})
