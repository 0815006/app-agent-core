"""Pydantic Settings 配置中心（环境变量 / .env 解析，双模式安全约束）。"""

from pathlib import Path
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RuntimeMode = Literal["server", "client"]
DbDialect = Literal["mysql", "sqlite"]


class Settings(BaseSettings):
    """双模式运行配置；client 模式强制 SQLite 且数据库路径由宿主传入。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    runtime_mode: RuntimeMode = "client"
    host: str = "127.0.0.1"
    port: int = 8100

    db_dialect: DbDialect = "sqlite"
    mysql_dsn: str = ""
    agent_core_db_path: str = ""

    internal_token: str = ""
    agent_core_token: str = ""

    workspace_roots: list[Path] = []
    skills_dir: Path | None = None
    max_turns: int = 20
    run_timeout_sec: int = 300
    max_tool_output_chars: int = 8000
    max_concurrent_runs_per_user: int = 2
    max_concurrent_runs_global: int = 8
    max_tool_calls_per_run: int = 30
    approval_ttl_sec: int = 900
    event_retention_days: int = 30
    max_events_per_run: int = 1000
    context_window_tokens: int = 24000
    context_summary_trigger_tokens: int = 16000
    model_timeout_sec: int = 60
    model_max_retries: int = 2
    model_retry_backoff_ms: int = 500
    tool_config_path: str = ""
    allowed_commands: list[str] = []

    model_base_url: str = ""
    model_api_key: str = ""
    model_name: str = ""

    @model_validator(mode="after")
    def _enforce_security_constraints(self) -> Self:
        positive_fields = {
            "max_turns": self.max_turns,
            "run_timeout_sec": self.run_timeout_sec,
            "max_tool_output_chars": self.max_tool_output_chars,
            "max_concurrent_runs_per_user": self.max_concurrent_runs_per_user,
            "max_concurrent_runs_global": self.max_concurrent_runs_global,
            "max_tool_calls_per_run": self.max_tool_calls_per_run,
            "approval_ttl_sec": self.approval_ttl_sec,
            "event_retention_days": self.event_retention_days,
            "max_events_per_run": self.max_events_per_run,
            "context_window_tokens": self.context_window_tokens,
            "context_summary_trigger_tokens": self.context_summary_trigger_tokens,
            "model_timeout_sec": self.model_timeout_sec,
        }
        for name, value in positive_fields.items():
            if value <= 0:
                raise ValueError(f"{name} 必须为正整数")
        if self.model_max_retries < 0 or self.model_retry_backoff_ms < 0:
            raise ValueError("model_max_retries 与 model_retry_backoff_ms 不得为负数")
        # 红线：禁止默认绑定非回环地址
        if self.host != "127.0.0.1":
            raise ValueError("HOST 必须为 127.0.0.1，禁止绑定外部地址")
        if self.runtime_mode == "client":
            if self.db_dialect != "sqlite":
                raise ValueError("client 模式强制 DB_DIALECT=sqlite")
            if not self.agent_core_db_path:
                raise ValueError("client 模式必须由宿主传入 AGENT_CORE_DB_PATH，禁止自造路径")
        if self.runtime_mode == "server" and self.db_dialect == "mysql" and not self.mysql_dsn:
            raise ValueError("server 模式使用 mysql 时必须提供 MYSQL_DSN")
        return self
