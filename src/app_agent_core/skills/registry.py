"""通用 Skill 注册表：发现 SKILL.md，并向智能体提供只读访问工具。"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agents import function_tool

from app_agent_core.config.settings import Settings

_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


class SkillRegistryError(Exception):
    """Skill 目录或引用路径不合法。"""


@dataclass(frozen=True)
class SkillEntry:
    """一个可被智能体读取的本地 Skill。"""

    name: str
    description: str
    root: Path

    @property
    def skill_file(self) -> Path:
        return self.root / "SKILL.md"

    def read(self, reference_path: str = "") -> str:
        if reference_path.strip():
            candidate = Path(reference_path)
            if candidate.is_absolute():
                raise SkillRegistryError("Skill 引用路径必须是相对路径")
            target = (self.root / candidate).resolve()
        else:
            target = self.skill_file.resolve()
        root = self.root.resolve()
        if not target.is_relative_to(root):
            raise SkillRegistryError("Skill 引用路径越出技能目录")
        if not target.is_file():
            raise SkillRegistryError(f"Skill 文件不存在: {reference_path or 'SKILL.md'}")
        return target.read_text(encoding="utf-8", errors="replace")


class SkillRegistry:
    """按目录名发现 skills/<name>/SKILL.md，不执行业务代码。"""

    def __init__(self, root: Path | None, entries: dict[str, SkillEntry]) -> None:
        self.root = root
        self.entries = entries

    @classmethod
    def discover(cls, settings: Settings) -> SkillRegistry:
        root = resolve_skills_dir(settings)
        if root is None or not root.exists():
            return cls(root, {})
        if not root.is_dir():
            raise SkillRegistryError(f"Skill 路径不是目录: {root}")
        entries: dict[str, SkillEntry] = {}
        for skill_file in sorted(root.glob("*/SKILL.md")):
            text = skill_file.read_text(encoding="utf-8", errors="replace")
            metadata = _frontmatter(text)
            name = metadata.get("name") or skill_file.parent.name
            description = metadata.get("description") or _fallback_description(text)
            if name in entries:
                raise SkillRegistryError(f"Skill 名称重复: {name}")
            entries[name] = SkillEntry(name=name, description=description, root=skill_file.parent)
        return cls(root, entries)

    def catalog(self) -> list[dict[str, str]]:
        return [
            {"name": item.name, "description": item.description}
            for item in sorted(self.entries.values(), key=lambda entry: entry.name)
        ]

    def read(self, skill_name: str, reference_path: str = "") -> str:
        entry = self.entries.get(skill_name)
        if entry is None:
            raise SkillRegistryError(f"未知 Skill: {skill_name}")
        return entry.read(reference_path)


def resolve_skills_dir(settings: Settings) -> Path | None:
    """显式配置优先；冻结态取可执行文件同级 skills；开发态取工程根 skills。"""

    if settings.skills_dir is not None:
        root = settings.skills_dir.expanduser().resolve()
        if not root.is_dir():
            raise SkillRegistryError(f"SKILLS_DIR 不存在或不是目录: {root}")
        return root
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "skills"
    return Path(__file__).resolve().parents[3] / "skills"


def build_skill_tools(settings: Settings) -> list[Any]:
    registry = SkillRegistry.discover(settings)

    @function_tool
    def list_skills() -> str:
        """列出当前运行目录中可用的只读 Skill 名称与用途。"""

        return json.dumps(registry.catalog(), ensure_ascii=False)

    @function_tool
    def read_skill(skill_name: str, reference_path: str = "") -> str:
        """读取指定 Skill 的 SKILL.md 或 references 下的参考文档。

        Args:
            skill_name: list_skills 返回的技能名称。
            reference_path: 可选相对路径，例如 references/capacity-planning.md。
        """

        try:
            text = registry.read(skill_name, reference_path)
        except SkillRegistryError as exc:
            return f"Skill 读取失败: {exc}"
        limit = settings.max_tool_output_chars
        return text if len(text) <= limit else f"{text[:limit]}...[truncated]"

    return [list_skills, read_skill]


def _frontmatter(text: str) -> dict[str, str]:
    match = _FRONTMATTER.match(text)
    if match is None:
        return {}
    result: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line or line.startswith((" ", "\t")):
            continue
        key, value = line.split(":", 1)
        if key.strip() in {"name", "description"}:
            result[key.strip()] = value.strip().strip("'\"")
    return result


def _fallback_description(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith(("---", "#")):
            return stripped[:240]
    return "未提供技能说明"
