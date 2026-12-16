"""按 RUNTIME_MODE=server|client 动态装配工具集。"""

from typing import Any

from app_agent_core.config.settings import Settings


def build_tools(settings: Settings) -> list[Any]:
    """server：沙箱只读 + 配置化 HTTP 占位；client：白名单读写 + 受控命令。"""
    if settings.runtime_mode == "server":
        from app_agent_core.tools.server_tools import build_server_tools

        return build_server_tools(settings)
    from app_agent_core.tools.client_tools import build_client_tools

    return build_client_tools(settings)
