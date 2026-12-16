"""无 shell 的受控命令执行器：白名单 + 元字符拦截 + 超时 + 输出上限。"""

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

SHELL_META_RE = re.compile(r"[|&;<>`$]")
TRUNCATION_MARK = "...[truncated]"


class CommandError(Exception):
    """命令校验失败、超时或执行异常。"""


@dataclass
class CommandResult:
    status: str
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    truncated: bool


def _truncate(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit] + TRUNCATION_MARK, True


async def run_command(
    argv: list[str],
    cwd: Path,
    allowed_commands: list[str],
    timeout_sec: int,
    max_output_chars: int,
) -> CommandResult:
    if not argv:
        raise CommandError("命令不能为空")
    executable = Path(argv[0]).name
    if executable not in allowed_commands and argv[0] not in allowed_commands:
        raise CommandError(f"命令不在白名单: {executable}")
    for arg in argv[1:]:
        if SHELL_META_RE.search(arg):
            raise CommandError("命令参数包含 shell 元字符，已拒绝")
    started = asyncio.get_event_loop().time()
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise CommandError(f"命令启动失败: {exc}") from exc
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except TimeoutError as exc:
        proc.kill()
        await proc.wait()
        raise CommandError("命令执行超时") from exc
    stdout, t1 = _truncate(stdout_b.decode("utf-8", errors="replace"), max_output_chars)
    stderr, t2 = _truncate(stderr_b.decode("utf-8", errors="replace"), max_output_chars)
    duration_ms = int((asyncio.get_event_loop().time() - started) * 1000)
    return CommandResult(
        status="completed" if proc.returncode == 0 else "failed",
        exit_code=proc.returncode or 0,
        stdout=stdout,
        stderr=stderr,
        duration_ms=duration_ms,
        truncated=t1 or t2,
    )
