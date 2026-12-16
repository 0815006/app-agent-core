"""MCP 注册表测试：白名单、审批策略与配置校验（不触网）。"""

import json
from pathlib import Path

import pytest

from app_agent_core.tools.mcp_registry import (
    McpConfigError,
    McpServerConfig,
    build_mcp_servers,
    load_mcp_configs,
)


def test_empty_config_returns_empty(tmp_path: Path) -> None:
    assert load_mcp_configs("", [tmp_path]) == []
    assert build_mcp_servers([]) == []


def test_load_valid_config(tmp_path: Path) -> None:
    config_file = tmp_path / "tools.json"
    config_file.write_text(
        json.dumps(
            {
                "mcp_servers": [
                    {
                        "name": "fs",
                        "transport": "stdio",
                        "command": "npx",
                        "args": ["-y", "server"],
                        "allowed_tools": ["read_file"],
                        "approval_policy": "always",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    configs = load_mcp_configs(str(config_file), [tmp_path])
    assert len(configs) == 1
    assert configs[0].name == "fs"
    assert configs[0].allowed_tools == ["read_file"]


def test_unknown_transport_rejected(tmp_path: Path) -> None:
    config_file = tmp_path / "tools.json"
    config_file.write_text(
        json.dumps({"mcp_servers": [{"name": "x", "transport": "carrier"}]}),
        encoding="utf-8",
    )
    with pytest.raises(McpConfigError):
        load_mcp_configs(str(config_file), [tmp_path])


def test_build_stdio_server_with_filter() -> None:
    config = McpServerConfig(
        name="fs",
        transport="stdio",
        command="npx",
        args=["-y", "server"],
        allowed_tools=["read_file", "list_files"],
        approval_policy="always",
    )
    servers = build_mcp_servers([config])
    assert len(servers) == 1
    assert servers[0].name == "fs"
