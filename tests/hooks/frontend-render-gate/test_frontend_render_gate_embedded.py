from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from _helpers.hook_assertions import HookResult, assert_allowed, assert_blocked

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.ui_surface import Surface, embedded_surface  # noqa: E402

HOOK = "frontend-render-gate"


def _git(root: Path, *args: str) -> None:
    isolated = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        timeout=30,
        capture_output=True,
        env={**os.environ, **isolated},
    )


@pytest.fixture
def commit(tool_use, run_hook, tmp_path: Path):
    def _run(*names: str, command: str = "git commit -m x") -> HookResult:
        _git(tmp_path, "init", "-q", "-b", "main")
        for name in names:
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")
        _git(tmp_path, "add", "-f", ".")
        payload = tool_use("Bash", {"command": command}, cwd=str(tmp_path))
        return run_hook(HOOK, payload)

    return _run


BOARD = "fw/sdkconfig.defaults"


def test_a_hud_change_with_no_capture_is_reported_as_unverified(commit):
    # Arrange
    names = (BOARD, "fw/main/board_ui.c")

    # Act
    result = commit(*names)

    # Assert
    assert_allowed(result)
    message = json.loads(result.stdout)["systemMessage"]
    assert "unverified" in message
    assert "fw/main/board_ui.c" in message


@pytest.mark.parametrize(
    "extra",
    [
        ("docs/menu-after.png",),
        ("fw/tests/snapshots/menu.golden",),
    ],
)
def test_a_hud_change_with_a_capture_is_quiet(commit, extra):
    # Arrange
    names = (BOARD, "fw/main/board_ui.c", *extra)

    # Act
    result = commit(*names)

    # Assert
    assert_allowed(result)
    assert result.stdout == ""


def test_the_same_file_outside_a_hardware_repository_is_quiet(commit):
    # Arrange
    names = ("src/game_ui.c",)

    # Act
    result = commit(*names)

    # Assert
    assert_allowed(result)
    assert result.stdout == ""


def test_a_web_change_beside_it_still_blocks(commit):
    # Arrange
    names = (BOARD, "fw/main/board_ui.c", "web/app.css")

    # Act
    result = commit(*names)

    # Assert
    assert_blocked(result, "web/app.css")


def test_a_command_that_is_not_a_commit_is_quiet(commit):
    # Arrange
    names = (BOARD, "fw/main/board_ui.c")

    # Act
    result = commit(*names, command="git status")

    # Assert
    assert result.stdout == ""


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("fw/neo_ui.c", Surface.EMBEDDED),
        ("rtl/hud_overlay.v", Surface.EMBEDDED),
        ("fw/menu.h", Surface.EMBEDDED),
        ("fw/font_8x8.c", Surface.EMBEDDED),
        ("fw/build/ui.c", None),
        ("fw/tests/menu.c", None),
        ("fw/uid.c", None),
        ("fw/menu.py", None),
    ],
)
def test_a_file_that_draws_on_the_device_is_recognised(path, expected):
    # Arrange
    name = path

    # Act
    found = embedded_surface(name)

    # Assert
    assert found is expected
