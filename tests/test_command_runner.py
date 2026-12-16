"""受控命令执行器测试：白名单、元字符、超时与输出上限。"""

import sys
from pathlib import Path

import pytest

from app_agent_core.tools.command_runner import CommandError, run_command


async def test_allowed_command_executes(tmp_path: Path) -> None:
    result = await run_command(
        [sys.executable, "-c", "print('ok')"],
        cwd=tmp_path,
        allowed_commands=[Path(sys.executable).name],
        timeout_sec=10,
        max_output_chars=1000,
    )
    assert result.exit_code == 0
    assert "ok" in result.stdout


async def test_command_not_in_allowlist_rejected(tmp_path: Path) -> None:
    with pytest.raises(CommandError):
        await run_command(
            [sys.executable, "-c", "print('x')"],
            cwd=tmp_path,
            allowed_commands=["git"],
            timeout_sec=10,
            max_output_chars=1000,
        )


async def test_shell_metachar_rejected(tmp_path: Path) -> None:
    with pytest.raises(CommandError):
        await run_command(
            [sys.executable, "-c", "print('x'); print('y')"],
            cwd=tmp_path,
            allowed_commands=[Path(sys.executable).name],
            timeout_sec=10,
            max_output_chars=1000,
        )


async def test_timeout(tmp_path: Path) -> None:
    with pytest.raises(CommandError):
        await run_command(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            cwd=tmp_path,
            allowed_commands=[Path(sys.executable).name],
            timeout_sec=1,
            max_output_chars=1000,
        )


async def test_output_truncated(tmp_path: Path) -> None:
    result = await run_command(
        [sys.executable, "-c", "print('x'*500)"],
        cwd=tmp_path,
        allowed_commands=[Path(sys.executable).name],
        timeout_sec=10,
        max_output_chars=50,
    )
    assert result.truncated is True
    assert len(result.stdout) <= 80
