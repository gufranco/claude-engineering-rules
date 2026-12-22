from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from _helpers.hook_assertions import assert_allowed, assert_blocked

ROOT = Path(__file__).resolve().parents[3]
HOOK = ROOT / "hooks" / "staged-scope-guard.py"

GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], check=True, cwd=str(repo), env=GIT_ENV, timeout=30)


@pytest.fixture()
def git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "commit.gpgsign", "false")
    (repo / "base.txt").write_text("base\n")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-q", "-m", "init")
    for name in ("left.txt", "right.txt", "docs/guide.md"):
        (repo / name).write_text(f"{name}\n")
    monkeypatch.chdir(repo)
    monkeypatch.delenv("STAGED_SCOPE_GUARD_DISABLE", raising=False)
    return repo


def _payload(tool_use, command: str, cwd: Path) -> dict[str, object]:
    return {**tool_use("Bash", {"command": command}), "cwd": str(cwd)}


def test_a_file_staged_earlier_blocks_a_commit_that_adds_other_paths(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    _git(git_repo, "add", "left.txt")
    command = "git add right.txt && git commit -m 'feat: add right'"

    # Act
    result = run_hook(HOOK, _payload(tool_use, command, git_repo))

    # Assert
    _code, stderr = assert_blocked(result, "left.txt")
    assert "git restore --staged left.txt" in stderr


def test_a_commit_naming_every_staged_path_is_allowed(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    _git(git_repo, "add", "left.txt")
    command = "git add left.txt right.txt && git commit -m 'feat: add both'"

    # Act
    result = run_hook(HOOK, _payload(tool_use, command, git_repo))

    # Assert
    assert_allowed(result)


def test_an_added_directory_covers_the_files_staged_inside_it(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    _git(git_repo, "add", "docs/guide.md")
    command = "git add docs/ right.txt && git commit -m 'docs: add guide'"

    # Act
    result = run_hook(HOOK, _payload(tool_use, command, git_repo))

    # Assert
    assert_allowed(result)


def test_paths_named_from_a_subdirectory_match_the_staged_names(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    _git(git_repo, "add", "docs/guide.md")
    command = "git add guide.md && git commit -m 'docs: add guide'"

    # Act
    result = run_hook(HOOK, _payload(tool_use, command, git_repo / "docs"))

    # Assert
    assert_allowed(result)


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m 'feat: commit the index'",
        "git add -A && git commit -m 'feat: everything'",
        "git add right.txt && git commit -am 'feat: all tracked'",
        "git status",
    ],
)
def test_a_commit_whose_scope_is_the_whole_index_is_allowed(
    git_repo: Path, tool_use, run_hook, command: str
) -> None:
    # Arrange
    _git(git_repo, "add", "left.txt")

    # Act
    result = run_hook(HOOK, _payload(tool_use, command, git_repo))

    # Assert
    assert_allowed(result)


def test_a_directory_outside_a_repository_is_allowed(
    tmp_path: Path, tool_use, run_hook
) -> None:
    # Arrange
    command = "git add a.txt && git commit -m 'feat: a'"

    # Act
    result = run_hook(HOOK, _payload(tool_use, command, tmp_path))

    # Assert
    assert_allowed(result)


def test_the_disable_variable_lets_the_commit_through(
    git_repo: Path, tool_use, run_hook, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    _git(git_repo, "add", "left.txt")
    monkeypatch.setenv("STAGED_SCOPE_GUARD_DISABLE", "1")
    command = "git add right.txt && git commit -m 'feat: add right'"

    # Act
    result = run_hook(HOOK, _payload(tool_use, command, git_repo))

    # Assert
    assert_allowed(result)
