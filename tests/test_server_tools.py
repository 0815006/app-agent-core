"""server 模式工具测试：只读隔离与配置化 HTTP Tool。"""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app_agent_core.runtime.tool_context import (
    ToolContext,
    reset_tool_context,
    set_tool_context,
)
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


def test_server_read_tool_uses_scoped_workspace(tmp_path: Path) -> None:
    from tests.conftest import make_settings

    from app_agent_core.tools.server_tools import build_server_tools

    settings = make_settings(tmp_path, "server")
    tools = {t.name: t for t in build_server_tools(settings)}
    ctx = ToolContext("u1", "t1", "s1", "r1", "ws")
    scoped = resolve_scoped_path("note.txt", settings.workspace_roots, ctx)
    scoped.parent.mkdir(parents=True, exist_ok=True)
    scoped.write_text("scoped-content", encoding="utf-8")
    # 全局根下同名文件不应被读到
    (settings.workspace_roots[0] / "note.txt").write_text("global", encoding="utf-8")
    from types import SimpleNamespace

    sdk_ctx = SimpleNamespace(
        tool_name="read_workspace_file",
        run_config=SimpleNamespace(trace_include_sensitive_data=False),
        _function_tool_arguments=None,
    )

    async def invoke():
        token = set_tool_context(ctx)
        try:
            return await tools["read_workspace_file"].on_invoke_tool(
                sdk_ctx, '{"path": "note.txt"}'
            )
        finally:
            reset_tool_context(token)

    output = asyncio.run(invoke())
    assert "scoped-content" in str(output)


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


async def test_http_endpoint_forwards_env_and_runtime_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_INTERNAL_TOKEN", "secret-token")
    config = HttpEndpointConfig(
        key="caption_file_content",
        method="GET",
        url="https://example.invalid/internal/file",
        headers_env={"X-Internal-Token": "TEST_INTERNAL_TOKEN"},
        forward_context_headers=True,
    )
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update({key.lower(): value for key, value in request.headers.items()})
        return httpx.Response(200, json={"text": "ok"})

    result = await call_http_endpoint(
        config,
        {"file_id": 9},
        transport=httpx.MockTransport(handler),
        context_headers={"X-User-Id": "7", "X-Tenant-Id": "default"},
    )
    assert json.loads(result)["text"] == "ok"
    assert captured["x-internal-token"] == "secret-token"
    assert captured["x-user-id"] == "7"
    assert captured["x-tenant-id"] == "default"


async def test_http_unknown_endpoint_rejected() -> None:
    with pytest.raises(ValueError):
        await call_http_endpoint(None, {})
