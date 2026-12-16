"""client 模式工具测试：审批标记、删除限制与命令白名单。"""

from pathlib import Path

from tests.conftest import make_settings

from app_agent_core.tools.client_tools import build_client_tools, is_dangerous_command


def test_write_and_delete_need_approval(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "client")
    tools = {t.name: t for t in build_client_tools(settings)}
    assert tools["write_local_file"].needs_approval is True
    assert tools["run_local_command"].needs_approval is True
    assert tools["delete_local_path"].needs_approval is True
    assert tools["read_local_file"].needs_approval is False


def test_dangerous_command_blocked() -> None:
    assert is_dangerous_command("rm -rf /") is True
    assert is_dangerous_command("git push --force") is True
    assert is_dangerous_command("git status") is False
