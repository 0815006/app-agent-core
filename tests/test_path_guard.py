"""path_guard 路径穿越防卫测试。"""

from pathlib import Path

import pytest

from app_agent_core.tools.path_guard import PathGuardError, resolve_safe_path


@pytest.fixture()
def roots(tmp_path: Path) -> list[Path]:
    allowed = tmp_path / "workspace"
    allowed.mkdir()
    (allowed / "sub").mkdir()
    return [allowed]


def test_valid_subpath_allowed(roots: list[Path]) -> None:
    result = resolve_safe_path("sub/file.txt", roots)
    assert result == (roots[0] / "sub" / "file.txt").resolve()


def test_relative_path_without_root_uses_first_root(roots: list[Path]) -> None:
    result = resolve_safe_path("note.md", roots)
    assert result.is_relative_to(roots[0])


def test_dotdot_escape_rejected(roots: list[Path], tmp_path: Path) -> None:
    with pytest.raises(PathGuardError):
        resolve_safe_path("../outside.txt", roots)
    with pytest.raises(PathGuardError):
        resolve_safe_path("sub/../../outside.txt", roots)


def test_absolute_path_inside_root_allowed(roots: list[Path]) -> None:
    inside = roots[0] / "sub" / "a.txt"
    assert resolve_safe_path(str(inside), roots) == inside.resolve()


def test_absolute_path_outside_root_rejected(roots: list[Path], tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere" / "a.txt"
    with pytest.raises(PathGuardError):
        resolve_safe_path(str(outside), roots)


def test_symlink_escape_rejected(roots: list[Path], tmp_path: Path) -> None:
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    link = roots[0] / "link"
    try:
        link.symlink_to(outside_dir, target_is_directory=True)
    except OSError:
        pytest.skip("当前系统不允许创建符号链接")
    with pytest.raises(PathGuardError):
        resolve_safe_path("link/secret.txt", roots)


def test_empty_roots_rejected() -> None:
    with pytest.raises(PathGuardError):
        resolve_safe_path("a.txt", [])


def test_empty_path_rejected(roots: list[Path]) -> None:
    with pytest.raises(PathGuardError):
        resolve_safe_path("", roots)
