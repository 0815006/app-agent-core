"""client 模式骨架工具：白名单文件读写 + 受控命令（写/删/执行强制审批）。"""

import re
from typing import Any

from agents import function_tool

from app_agent_core.config.settings import Settings
from app_agent_core.tools.path_guard import PathGuardError, resolve_safe_path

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
        try:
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
        try:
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
        # 脚手架阶段：受控执行器留待业务接入，先返回占位说明
        return f"受控命令占位：cwd={resolved} command={command}（执行器待接入）"

    return [read_local_file, write_local_file, run_local_command]
