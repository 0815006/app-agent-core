"""敏感字段递归脱敏。"""

from collections.abc import Mapping
from typing import Any

SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "token",
    "secret",
    "password",
    "authorization",
    "cookie",
    "internal_token",
    "agent_core_token",
    "model_api_key",
}
MASK = "***"


def redact_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    """递归掩码敏感键；列表与嵌套字典同样处理。"""
    result: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower() in SENSITIVE_KEYS:
            result[key] = MASK
        elif isinstance(value, Mapping):
            result[key] = redact_mapping(value)
        elif isinstance(value, list):
            result[key] = [
                redact_mapping(item) if isinstance(item, Mapping) else item for item in value
            ]
        else:
            result[key] = value
    return result
