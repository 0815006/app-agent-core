"""Skill 发现、只读引用与工具加载测试。"""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from tests.conftest import make_settings

from app_agent_core.skills.registry import SkillRegistryError, build_skill_tools


def _write_skill(root: Path, name: str, reference: str = "容量规划参考") -> None:
    skill_dir = root / name
    (skill_dir / "references").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\n"
        "description: 容量分析技能\n"
        "---\n"
        "# 技能说明\n",
        encoding="utf-8",
    )
    (skill_dir / "references" / "capacity.md").write_text(reference, encoding="utf-8")


def _sdk_context(name: str) -> SimpleNamespace:
    return SimpleNamespace(
        tool_name=name,
        run_config=SimpleNamespace(trace_include_sensitive_data=False),
        _function_tool_arguments=None,
    )


def test_registry_discovers_and_reads_reference(tmp_path: Path) -> None:
    skills = tmp_path / "skills"
    _write_skill(skills, "monitoring-expert")
    settings = make_settings(tmp_path, "server", skills_dir=skills)

    tools = {tool.name: tool for tool in build_skill_tools(settings)}

    async def invoke() -> tuple[str, str]:
        catalog = await tools["list_skills"].on_invoke_tool(_sdk_context("list_skills"), "{}")
        content = await tools["read_skill"].on_invoke_tool(
            _sdk_context("read_skill"),
            '{"skill_name":"monitoring-expert","reference_path":"references/capacity.md"}',
        )
        return str(catalog), str(content)

    catalog, content = asyncio.run(invoke())
    assert json.loads(catalog)[0]["name"] == "monitoring-expert"
    assert content == "容量规划参考"


def test_registry_rejects_traversal(tmp_path: Path) -> None:
    skills = tmp_path / "skills"
    _write_skill(skills, "monitoring-expert")
    registry = build_skill_tools(make_settings(tmp_path, "server", skills_dir=skills))

    with pytest.raises(SkillRegistryError):
        # 直接通过注册表读取，避免工具把异常转换为字符串后掩盖越界。
        from app_agent_core.skills.registry import SkillRegistry

        SkillRegistry.discover(make_settings(tmp_path, "server", skills_dir=skills)).read(
            "monitoring-expert", "../../secret.txt"
        )
    assert len(registry) == 2


def test_bundled_monitoring_expert_is_discoverable(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, "server")

    tools = {tool.name: tool for tool in build_skill_tools(settings)}

    async def invoke() -> str:
        return str(
            await tools["list_skills"].on_invoke_tool(_sdk_context("list_skills"), "{}")
        )

    names = {item["name"] for item in json.loads(asyncio.run(invoke()))}
    assert "monitoring-expert" in names
