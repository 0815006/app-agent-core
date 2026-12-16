"""规范化防路径穿越校验：拒绝 ..、符号链接逃逸与白名单外绝对路径。"""

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app_agent_core.runtime.tool_context import ToolContext


class PathGuardError(Exception):
    """路径越出授权白名单或存在穿越风险时抛出。"""


def resolve_safe_path(raw_path: str, allowed_roots: Sequence[Path]) -> Path:
    """将 raw_path 解析为绝对真实路径，并校验落在授权根目录内。

    - 相对路径以第一个授权根为基准；
    - 使用 resolve() 展开 .. 与符号链接后再校验，防止链接逃逸；
    - 任一校验失败抛出 PathGuardError。
    """
    if not raw_path or not raw_path.strip():
        raise PathGuardError("路径不能为空")
    if not allowed_roots:
        raise PathGuardError("授权目录白名单为空，拒绝一切路径访问")

    roots = [Path(r).resolve() for r in allowed_roots]
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = roots[0] / candidate
    resolved = candidate.resolve(strict=False)

    if not any(resolved.is_relative_to(root) for root in roots):
        raise PathGuardError(f"路径越出授权目录白名单: {raw_path}")
    return resolved


def resolve_scoped_path(
    raw_path: str, allowed_roots: Sequence[Path], context: "ToolContext"
) -> Path:
    """按 user/tenant/session 解析隔离工作区，再执行路径守卫。"""
    if not allowed_roots:
        raise PathGuardError("授权目录白名单为空，拒绝一切路径访问")
    scoped_root = (
        Path(allowed_roots[0])
        / context.tenant_id
        / context.user_id
        / context.session_id
    )
    return resolve_safe_path(raw_path, [scoped_root])
