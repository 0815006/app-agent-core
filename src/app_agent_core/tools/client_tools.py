"""client 模式骨架工具：白名单文件读写 + 受控命令（写/删/执行强制审批）。"""

import asyncio
import re
import shlex
from typing import Any

from agents import function_tool

from app_agent_core.config.settings import Settings
from app_agent_core.runtime.tool_context import current_tool_context
from app_agent_core.tools.command_runner import CommandError, run_command
from app_agent_core.tools.path_guard import PathGuardError, resolve_safe_path, resolve_scoped_path

# 高危命令黑名单（拦截明显危险指令；命中直接拒绝，不进入审批）
DANGEROUS_COMMAND_RE = re.compile(
    r"(rm\s+-rf|rm\s+-fr|remove-item.*-recurse.*-force|rmdir\s+/s|del\s+/[fsq]|"
    r"format-volume|format\s+[a-z]:|diskpart|shutdown|reg\s+delete|"
    r"git\s+push\s+--force|git\s+reset\s+--hard|drop\s+table|truncate\s+table)",
    re.IGNORECASE,
)


def is_dangerous_command(command: str) -> bool:
    return bool(DANGEROUS_COMMAND_RE.search(command))


def build_client_tools(settings: Settings) -> list[Any]:
    """读工具免审批；写/执行工具 needs_approval=True 强制人工确认。"""

    @function_tool
    def read_local_file(path: str) -> str:
        """读取用户授权白名单目录内的文本文件。

        Args:
            path: 授权目录内的文件路径（相对或绝对）。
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
        return resolved.read_text(encoding="utf-8", errors="replace")[
            : settings.max_tool_output_chars
        ]

    @function_tool(needs_approval=True)
    def write_local_file(path: str, content: str) -> str:
        """向用户授权白名单目录写入文本文件（需人工审批）。

        Args:
            path: 授权目录内的目标文件路径。
            content: 待写入的文本内容。
        """
        ctx = current_tool_context()
        try:
            if ctx is not None:
                resolved = resolve_scoped_path(path, settings.workspace_roots, ctx)
            else:
                resolved = resolve_safe_path(path, settings.workspace_roots)
        except PathGuardError as exc:
            return f"路径校验失败: {exc}"
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(content, encoding="utf-8")
        return f"已写入 {resolved}"

    @function_tool(needs_approval=True)
    def run_local_command(command: str, working_dir: str) -> str:
        """在授权目录内执行受控命令（需人工审批；高危命令直接拒绝）。

        Args:
            command: 待执行命令字符串。
            working_dir: 授权目录内的工作目录。
        """
        if is_dangerous_command(command):
            return "命令命中高危黑名单，已拒绝执行"
        try:
            resolved = resolve_safe_path(working_dir, settings.workspace_roots)
        except PathGuardError as exc:
            return f"工作目录校验失败: {exc}"
        if not settings.allowed_commands:
            return "未配置命令白名单，命令工具已禁用"
        try:
            argv = shlex.split(command, posix=False)
        except ValueError as exc:
            return f"命令解析失败: {exc}"
        try:
            result = asyncio.run(
                run_command(
                    argv,
                    resolved,
                    settings.allowed_commands,
                    timeout_sec=settings.run_timeout_sec,
                    max_output_chars=settings.max_tool_output_chars,
                )
            )
        except CommandError as exc:
            return f"命令执行失败: {exc}"
        return f"exit={result.exit_code}\nstdout={result.stdout}\nstderr={result.stderr}"

    @function_tool(needs_approval=True)
    def delete_local_path(path: str) -> str:
        """删除授权目录内的单个文件或空目录（需人工审批；禁止递归删除）。

        Args:
            path: 授权目录内的目标路径。
        """
        ctx = current_tool_context()
        try:
            if ctx is not None:
                resolved = resolve_scoped_path(path, settings.workspace_roots, ctx)
            else:
                resolved = resolve_safe_path(path, settings.workspace_roots)
        except PathGuardError as exc:
            return f"路径校验失败: {exc}"
        if resolved.is_file():
            resolved.unlink()
            return f"已删除文件 {resolved}"
        if resolved.is_dir():
            if any(resolved.iterdir()):
                return "目录非空，禁止递归删除"
            resolved.rmdir()
            return f"已删除空目录 {resolved}"
        return f"路径不存在: {path}"

    return [read_local_file, write_local_file, run_local_command, delete_local_path]
