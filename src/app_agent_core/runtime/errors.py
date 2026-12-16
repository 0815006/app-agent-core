"""模型错误分类与可重试判断。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelError:
    code: str
    message: str
    retryable: bool


def classify_model_error(exc: Exception) -> ModelError:
    """把异常映射为固定错误码；未知错误默认不可重试。"""
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if isinstance(exc, TimeoutError) or "timeout" in name:
        return ModelError("MODEL_TIMEOUT", "模型请求超时", True)
    if "ratelimit" in name or "rate_limit" in text or "429" in text:
        return ModelError("MODEL_RATE_LIMITED", "模型限流", True)
    if isinstance(exc, ConnectionError) or "connection" in name or "apiconnection" in name:
        return ModelError("MODEL_UNAVAILABLE", "模型连接失败", True)
    if "internalserver" in name or "500" in text or "503" in text:
        return ModelError("MODEL_UNAVAILABLE", "模型服务暂不可用", True)
    if isinstance(exc, ValueError) or "badrequest" in name or "invalid" in name:
        return ModelError("MODEL_INVALID_REQUEST", "模型请求参数或配置错误", False)
    return ModelError("INTERNAL_ERROR", str(exc) or "未分类内部错误", False)
