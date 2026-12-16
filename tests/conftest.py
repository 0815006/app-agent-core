"""公共夹具：临时 SQLite、Mock 执行器工厂与双模式 TestClient。"""

from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_agent_core.config.settings import Settings
from app_agent_core.main import create_app
from app_agent_core.runtime.protocol import RuntimeEvent


def make_settings(tmp_path: Path, mode: str, **overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "runtime_mode": mode,
        "host": "127.0.0.1",
        "port": 0,
        "db_dialect": "sqlite",
        "agent_core_db_path": str(tmp_path / "agent_core_db.sqlite"),
        "internal_token": "test-internal-token",
        "agent_core_token": "test-agent-token",
        "workspace_roots": [tmp_path / "ws"],
        "model_name": "",
    }
    base.update(overrides)
    (tmp_path / "ws").mkdir(exist_ok=True)
    return Settings(**base)


@pytest.fixture()
def client_app(tmp_path: Path) -> Iterator[TestClient]:
    settings = make_settings(tmp_path, "client")
    with TestClient(create_app(settings)) as tc:
        yield tc


@pytest.fixture()
def server_app(tmp_path: Path) -> Iterator[TestClient]:
    settings = make_settings(tmp_path, "server")
    with TestClient(create_app(settings)) as tc:
        yield tc


@pytest.fixture()
def client_headers() -> dict[str, str]:
    return {"X-Agent-Token": "test-agent-token"}


@pytest.fixture()
def server_headers() -> dict[str, str]:
    return {
        "X-Internal-Token": "test-internal-token",
        "X-User-Id": "u-100",
        "X-Tenant-Id": "t-1",
    }


def scripted_executor(
    script: list[RuntimeEvent], *, pause_after: bool = False
) -> Callable[..., Any]:
    """构造按脚本吐事件的 Mock 执行器工厂（签名与 OpenAIExecutor 一致）。"""

    class ScriptedExecutor:
        def __init__(
            self,
            settings: Settings,
            tools: list[Any] | None = None,
            mcp_servers: list[Any] | None = None,
        ) -> None:
            self.settings = settings

        async def run_stream(
            self,
            session_id: str,
            run_id: str,
            user_input: str,
            *,
            context: Any = None,
        ) -> AsyncIterator[RuntimeEvent]:
            for event in script:
                yield event

        async def resume_stream(
            self,
            session_id: str,
            run_id: str,
            paused_state: str,
            decisions: dict[str, tuple[str, str]],
            *,
            context: Any = None,
        ) -> AsyncIterator[RuntimeEvent]:
            approved = any(d[0] == "approve" for d in decisions.values())
            if approved:
                yield RuntimeEvent("tool_result", {"tool_name": "mock", "output": "done"})
                yield RuntimeEvent("message", {"text": "已按批准继续执行"})
            else:
                yield RuntimeEvent("message", {"text": "已按拒绝终止工具执行"})

    return ScriptedExecutor
