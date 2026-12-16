"""功能实现配置项扩展测试。"""

import pytest

from app_agent_core.config.settings import Settings


def test_extended_defaults() -> None:
    settings = Settings(
        runtime_mode="client",
        agent_core_db_path="C:/tmp/agent_core_db.sqlite",
    )
    assert settings.max_concurrent_runs_per_user == 2
    assert settings.max_concurrent_runs_global == 8
    assert settings.max_tool_calls_per_run == 30
    assert settings.approval_ttl_sec == 900
    assert settings.event_retention_days == 30
    assert settings.max_events_per_run == 1000
    assert settings.context_window_tokens == 24000
    assert settings.context_summary_trigger_tokens == 16000
    assert settings.model_timeout_sec == 60
    assert settings.model_max_retries == 2
    assert settings.tool_config_path == ""
    assert settings.allowed_commands == []


def test_extended_values_must_be_positive() -> None:
    with pytest.raises(ValueError):
        Settings(
            runtime_mode="client",
            agent_core_db_path="C:/tmp/agent_core_db.sqlite",
            max_concurrent_runs_per_user=0,
        )


def test_allowed_commands_accepts_list() -> None:
    settings = Settings(
        runtime_mode="client",
        agent_core_db_path="C:/tmp/agent_core_db.sqlite",
        allowed_commands=["git", "python"],
    )
    assert settings.allowed_commands == ["git", "python"]
