"""按 RUNTIME_MODE=server|client 动态装配工具集。"""

from typing import Any

from app_agent_core.config.settings import Settings
from app_agent_core.skills.registry import build_skill_tools
from app_agent_core.tools.mcp_registry import build_mcp_servers, load_mcp_configs


def build_function_tools(settings: Settings) -> list[Any]:
    """按模式装配内置函数工具。"""
    if settings.runtime_mode == "server":
        from app_agent_core.tools.server_tools import build_server_tools

        mode_tools = build_server_tools(settings)
    else:
        from app_agent_core.tools.client_tools import build_client_tools

        mode_tools = build_client_tools(settings)
    return [*mode_tools, *build_skill_tools(settings)]


def build_tools(settings: Settings) -> list[Any]:
    """兼容旧调用：仅返回函数工具（MCP server 单独装配）。"""
    return build_function_tools(settings)


def build_mcp(settings: Settings) -> list[Any]:
    """按配置装配 MCP server 列表（供 Agent.mcp_servers 使用）。"""
    mcp_configs = load_mcp_configs(settings.tool_config_path, settings.workspace_roots)
    return build_mcp_servers(mcp_configs)
