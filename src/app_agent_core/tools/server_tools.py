"""server 模式骨架工具：隔离沙箱只读与声明式 HTTP Tool 占位（禁宿主机 Shell）。"""

from typing import Any

from agents import function_tool

from app_agent_core.config.settings import Settings
from app_agent_core.tools.path_guard import PathGuardError, resolve_safe_path


def build_server_tools(settings: Settings) -> list[Any]:
    """server 模式仅提供沙箱只读工具与 HTTP Tool 占位，禁止宿主机命令。"""

    @function_tool
    def read_workspace_file(path: str) -> str:
        """读取授权工作区内的文本文件（只读）。

        Args:
            path: 相对于授权工作区根的文件路径。
        """
        try:
            resolved = resolve_safe_path(path, settings.workspace_roots)
        except PathGuardError as exc:
            return f"路径校验失败: {exc}"
        if not resolved.is_file():
            return f"文件不存在: {path}"
        text = resolved.read_text(encoding="utf-8", errors="replace")
        return text[: settings.max_tool_output_chars]

    @function_tool
    def http_tool_placeholder(endpoint_key: str, payload_json: str) -> str:
        """声明式配置化 HTTP 业务工具占位（脚手架阶段不发起真实请求）。

        Args:
            endpoint_key: 业务端点配置键（由业务侧配置注入）。
            payload_json: 请求负载 JSON 字符串。
        """
        return f"HTTP Tool 占位：endpoint={endpoint_key} 尚未接入配置化端点"

    return [read_workspace_file, http_tool_placeholder]
