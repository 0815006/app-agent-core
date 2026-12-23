"""server 模式骨架工具：隔离沙箱只读与声明式 HTTP Tool 占位（禁宿主机 Shell）。"""

import asyncio
import json
from typing import Any

from agents import function_tool

from app_agent_core.config.settings import Settings
from app_agent_core.runtime.tool_context import current_tool_context
from app_agent_core.tools.http_tool import HttpEndpointConfig, call_http_endpoint
from app_agent_core.tools.path_guard import PathGuardError, resolve_safe_path, resolve_scoped_path


def build_server_tools(settings: Settings) -> list[Any]:
    """server 模式仅提供沙箱只读工具与 HTTP Tool 占位，禁止宿主机命令。"""

    @function_tool
    def read_workspace_file(path: str) -> str:
        """读取授权工作区内的文本文件（只读）。

        Args:
            path: 相对于授权工作区根的文件路径。
        """
        ctx = current_tool_context()
        try:
            if ctx is not None:
                resolved = resolve_scoped_path(path, settings.workspace_roots, ctx)
            else:
                resolved = resolve_safe_path(path, settings.workspace_roots)
        except PathGuardError as exc:
            return f"路径校验失败: {exc}"
        if not resolved.is_file():
            return f"文件不存在: {path}"
        text = resolved.read_text(encoding="utf-8", errors="replace")
        return text[: settings.max_tool_output_chars]

    @function_tool
    def http_business_tool(endpoint_key: str, payload_json: str) -> str:
        """调用配置化 HTTP 业务端点（仅允许白名单端点，GET/POST）。

        Args:
            endpoint_key: 业务端点配置键（由业务侧配置注入）。
            payload_json: 请求负载 JSON 字符串。
        """
        config = _HTTP_ENDPOINTS.get(endpoint_key)
        if config is None:
            return f"未知 HTTP 端点配置键: {endpoint_key}"
        try:
            payload = json.loads(payload_json or "{}")
        except ValueError:
            return "payload_json 不是合法 JSON"
        context_headers: dict[str, str] = {}
        if config.forward_context_headers:
            ctx = current_tool_context()
            if ctx is not None:
                context_headers = {
                    "X-User-Id": ctx.user_id,
                    "X-Tenant-Id": ctx.tenant_id,
                    "X-Session-Id": ctx.session_id,
                    "X-Run-Id": ctx.run_id,
                }
        try:
            return asyncio.run(
                call_http_endpoint(config, payload, context_headers=context_headers)
            )
        except Exception as exc:
            return f"HTTP 调用失败: {exc}"

    return [read_workspace_file, http_business_tool]


# 端点配置由业务侧通过 config_loader 注入；默认空表示禁用
_HTTP_ENDPOINTS: dict[str, HttpEndpointConfig] = {}


def register_http_endpoints(endpoints: dict[str, HttpEndpointConfig]) -> None:
    _HTTP_ENDPOINTS.clear()
    _HTTP_ENDPOINTS.update(endpoints)
