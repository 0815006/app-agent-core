"""FastAPI 入口与 lifespan：启动迁移校验、模式装配、优雅退出。"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from app_agent_core import __version__
from app_agent_core.api.routes import router
from app_agent_core.config.settings import Settings
from app_agent_core.db.connection import Database
from app_agent_core.db.migrator import run_migrations
from app_agent_core.db.repositories import AgentRepository
from app_agent_core.db.run_event_repository import RunEventRepository
from app_agent_core.runtime.manager import RunManager
from app_agent_core.runtime.openai_executor import OpenAIExecutor
from app_agent_core.runtime.protocol import ExecutorFactory
from app_agent_core.runtime.recovery import RunRecoveryService
from app_agent_core.tools.config_loader import load_http_endpoints
from app_agent_core.tools.registry import build_mcp, build_tools
from app_agent_core.tools.server_tools import register_http_endpoints

logger = logging.getLogger(__name__)


def default_migrations_dir() -> Path:
    """开发态取仓库根 migrations/；冻结打包态取可执行文件同级 migrations/。"""
    import sys

    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "migrations"
    return Path(__file__).resolve().parents[2] / "migrations"


def create_app(
    settings: Settings | None = None,
    *,
    executor_factory: ExecutorFactory | None = None,
    migrations_dir: Path | None = None,
) -> FastAPI:
    """应用工厂；executor_factory 供测试注入 Mock 执行器。"""
    resolved = settings if settings is not None else Settings()  # type: ignore[call-arg]
    factory = executor_factory if executor_factory is not None else OpenAIExecutor
    migrations = migrations_dir if migrations_dir is not None else default_migrations_dir()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database(
            dialect=resolved.db_dialect,
            sqlite_path=resolved.agent_core_db_path or None,
            mysql_dsn=resolved.mysql_dsn,
        )
        # 启动迁移：任一失败抛错阻断启动，绝不带残缺库运行
        applied = run_migrations(db, migrations)
        if applied:
            logger.info("已执行迁移版本: %s", applied)
        repo = AgentRepository(db, max_content_chars=resolved.max_tool_output_chars)
        recovery = RunRecoveryService(db, repo, RunEventRepository(db))
        recovery.recover_on_startup()
        recovery.purge_expired(resolved.event_retention_days)
        if resolved.runtime_mode == "server":
            register_http_endpoints(
                load_http_endpoints(resolved.tool_config_path, resolved.workspace_roots)
            )
        executor = factory(resolved, build_tools(resolved), build_mcp(resolved))
        manager = RunManager(resolved, repo, executor)
        app.state.settings = resolved
        app.state.db = db
        app.state.repo = repo
        app.state.manager = manager
        try:
            yield
        finally:
            for record in manager.runs.values():
                if record.task and not record.task.done():
                    record.task.cancel()
            await asyncio.sleep(0)

    app = FastAPI(title="app-agent-core", version=__version__, lifespan=lifespan)
    app.include_router(router)
    return app


def main() -> None:
    settings = Settings()  # type: ignore[call-arg]
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
