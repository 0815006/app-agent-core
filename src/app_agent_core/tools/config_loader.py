"""非敏感工具配置 JSON 加载：HTTP 端点白名单。"""

import json
from pathlib import Path

from app_agent_core.tools.http_tool import HttpEndpointConfig


class ToolConfigError(Exception):
    """工具配置缺失、越界或格式错误；加载失败必须阻断启动。"""


def load_http_endpoints(
    config_path: str, allowed_roots: list[Path]
) -> dict[str, HttpEndpointConfig]:
    if not config_path:
        return {}
    path = Path(config_path).resolve()
    if allowed_roots and not any(path.is_relative_to(root.resolve()) for root in allowed_roots):
        raise ToolConfigError(f"工具配置路径越出授权目录: {config_path}")
    if not path.is_file():
        raise ToolConfigError(f"工具配置文件不存在: {config_path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ToolConfigError(f"工具配置不是合法 JSON: {exc}") from exc
    endpoints: dict[str, HttpEndpointConfig] = {}
    for item in data.get("http_endpoints", []):
        config = HttpEndpointConfig(
            key=item["key"],
            method=item.get("method", "POST"),
            url=item["url"],
            headers_env=item.get("headers_env", {}),
            timeout_sec=int(item.get("timeout_sec", 10)),
            max_response_chars=int(item.get("max_response_chars", 8000)),
            forward_context_headers=bool(item.get("forward_context_headers", False)),
        )
        endpoints[config.key] = config
    return endpoints
