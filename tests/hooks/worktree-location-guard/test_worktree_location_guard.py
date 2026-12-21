from __future__ import annotations

import sys
from pathlib import Path

import pytest
from _helpers.hook_assertions import HookResult, assert_allowed, assert_blocked

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_lib"))

from git_repo_fixture import GitRepo, new_git_repo  # noqa: E402

HOOK = "worktree-location-guard"


@pytest.fixture
def repo(tmp_path: Path) -> GitRepo:
    return new_git_repo(tmp_path)


def _bash(tool_use, run_hook, command: str, cwd: Path, env=None) -> HookResult:
    payload = tool_use("Bash", {"command": command}, cwd=str(cwd))
    return run_hook(HOOK, payload, env=env)


def test_a_sibling_worktree_named_after_the_repository_is_allowed(
    tool_use, run_hook, repo
):
    # Arrange
    command = "git worktree add -b feat/login ../repo-feat-login origin/main"

    # Act
    result = _bash(tool_use, run_hook, command, repo.root)

    # Assert
    assert_allowed(result)


def test_a_worktree_inside_the_repository_is_blocked_with_the_sibling_path(
    tool_use, run_hook, repo
):
    # Arrange
    command = "git worktree add .claude/worktrees/agent-1 -b agent-1"

    # Act
    result = _bash(tool_use, run_hook, command, repo.root)

    # Assert
    _code, stderr = assert_blocked(
        result, str(repo.root.resolve().parent / "repo-agent-1")
    )
    assert "git worktree remove" in stderr


def test_a_worktree_in_a_temp_folder_named_through_dash_c_is_blocked(
    tool_use, run_hook, repo, tmp_path
):
    # Arrange
    command = f"git -C {repo.root} worktree add /private/tmp/elsewhere/tree HEAD"

    # Act
    result = _bash(tool_use, run_hook, command, tmp_path)

    # Assert
    assert_blocked(result, "/private/tmp/elsewhere/tree")


def test_a_cd_into_the_repository_is_followed(tool_use, run_hook, repo, tmp_path):
    # Arrange
    command = f"cd {repo.root} && git worktree add ../repo-fix-crash -b fix/crash"

    # Act
    result = _bash(tool_use, run_hook, command, tmp_path)

    # Assert
    assert_allowed(result)


def test_a_move_out_of_the_sibling_layout_is_blocked(tool_use, run_hook, repo):
    # Arrange
    command = "git worktree move ../repo-old ~/.cache/old-tree"

    # Act
    result = _bash(tool_use, run_hook, command, repo.root)

    # Assert
    assert_blocked(result, ".cache/old-tree")


def test_a_move_into_the_sibling_layout_is_allowed(tool_use, run_hook, repo):
    # Arrange
    command = "git worktree move .worktrees/old ../repo-old"

    # Act
    result = _bash(tool_use, run_hook, command, repo.root)

    # Assert
    assert_allowed(result)


def test_a_path_built_from_a_substitution_is_blocked(tool_use, run_hook, repo):
    # Arrange
    command = 'git worktree add "$(mktemp -d)/tree" HEAD'

    # Act
    result = _bash(tool_use, run_hook, command, repo.root)

    # Assert
    assert_blocked(result, "literal path")


def test_a_worktree_outside_any_repository_is_blocked(tool_use, run_hook, tmp_path):
    # Arrange
    folder = tmp_path / "plain"
    folder.mkdir()

    # Act
    result = _bash(tool_use, run_hook, "git worktree add ../plain-x", folder)

    # Assert
    assert_blocked(result, "no repository")


def test_a_branch_option_value_is_not_read_as_the_path(tool_use, run_hook, repo):
    # Arrange
    command = "git worktree add -b ../outside --lock --reason held ../repo-held"

    # Act
    result = _bash(tool_use, run_hook, command, repo.root)

    # Assert
    assert_allowed(result)


@pytest.mark.parametrize(
    "command",
    [
        "git worktree list",
        "git worktree prune",
        "git worktree repair",
        "git -C",
        "git status",
        "git worktree move ../repo-only-one-operand",
        "git worktree add",
    ],
)
def test_commands_that_place_no_worktree_are_allowed(tool_use, run_hook, repo, command):
    # Arrange
    cwd = repo.root

    # Act
    result = _bash(tool_use, run_hook, command, cwd)

    # Assert
    assert_allowed(result)


def test_a_tool_other_than_bash_is_allowed(tool_use, run_hook, repo):
    # Arrange
    payload = tool_use("Read", {"file_path": str(repo.root / "x")}, cwd=str(repo.root))

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


def test_the_disable_variable_allows_the_command(tool_use, run_hook, repo):
    # Arrange
    env = {"WORKTREE_LOCATION_DISABLE": "1"}

    # Act
    result = _bash(tool_use, run_hook, "git worktree add .worktrees/x", repo.root, env)

    # Assert
    assert_allowed(result)
