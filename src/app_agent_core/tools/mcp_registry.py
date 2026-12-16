"""MCP 工具注册：白名单过滤与审批策略（默认非只读需审批）。"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class McpConfigError(Exception):
    """MCP 配置缺失、越界或格式错误；加载失败阻断启动。"""


@dataclass
class McpServerConfig:
    name: str
    transport: str
    url: str = ""
    command: str = ""
    args: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    approval_policy: str = "always"
    env_refs: dict[str, str] = field(default_factory=dict)


def load_mcp_configs(config_path: str, allowed_roots: list[Path]) -> list[McpServerConfig]:
    if not config_path:
        return []
    path = Path(config_path).resolve()
    if allowed_roots and not any(path.is_relative_to(root.resolve()) for root in allowed_roots):
        raise McpConfigError(f"MCP 配置路径越出授权目录: {config_path}")
    if not path.is_file():
        raise McpConfigError(f"MCP 配置文件不存在: {config_path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise McpConfigError(f"MCP 配置不是合法 JSON: {exc}") from exc
    configs: list[McpServerConfig] = []
    for item in data.get("mcp_servers", []):
        transport = item.get("transport", "")
        if transport not in ("stdio", "streamable_http", "sse"):
            raise McpConfigError(f"未知 MCP 传输方式: {transport}")
        configs.append(
            McpServerConfig(
                name=item["name"],
                transport=transport,
                url=item.get("url", ""),
                command=item.get("command", ""),
                args=item.get("args", []),
                allowed_tools=item.get("allowed_tools", []),
                approval_policy=item.get("approval_policy", "always"),
                env_refs=item.get("env_refs", {}),
            )
        )
    return configs


def build_mcp_servers(configs: list[McpServerConfig]) -> list[Any]:
    """按配置构造 SDK MCP server；未配置返回空列表。"""
    if not configs:
        return []
    from agents.mcp import MCPServerStdio, MCPServerStreamableHttp, create_static_tool_filter

    servers: list[Any] = []
    for config in configs:
        tool_filter = (
            create_static_tool_filter(allowed_tool_names=config.allowed_tools)
            if config.allowed_tools
            else None
        )
        require_approval: Any = config.approval_policy
        if config.transport == "stdio":
            servers.append(
                MCPServerStdio(
                    name=config.name,
                    params={"command": config.command, "args": config.args},
                    tool_filter=tool_filter,
                    require_approval=require_approval,
                )
            )
        else:
            servers.append(
                MCPServerStreamableHttp(
                    name=config.name,
                    params={"url": config.url},
                    tool_filter=tool_filter,
                    require_approval=require_approval,
                )
            )
    return servers
