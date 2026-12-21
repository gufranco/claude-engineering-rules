from __future__ import annotations

import sys
import zlib
from pathlib import Path

import pytest
from _helpers.hook_assertions import HookResult
from faker import Faker

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_lib"))

from git_repo_fixture import GitRepo, isolated_git_env, new_git_repo  # noqa: E402

HOOK = "worktree-remove"


@pytest.fixture
def fake(request: pytest.FixtureRequest) -> Faker:
    generator = Faker()
    generator.seed_instance(zlib.crc32(request.node.name.encode()))
    return generator


@pytest.fixture
def repo(tmp_path: Path, fake: Faker) -> GitRepo:
    created = new_git_repo(tmp_path)
    created.stage("README.md", fake.sentence())
    created.commit()
    return created


def _worktree(repo: GitRepo, name: str, *extra: str) -> GitRepo:
    path = repo.root.parent / f"repo-{name}"
    repo.git("worktree", "add", "-q", *extra, str(path))
    return GitRepo(path)


def _remove(tool_use, run_hook, path: Path) -> HookResult:
    payload = tool_use("", hook_event_name="WorktreeRemove", worktree_path=str(path))
    return run_hook(HOOK, payload, env=isolated_git_env())


def _branches(repo: GitRepo) -> list[str]:
    return repo.git("branch", "--format=%(refname:short)").split()


def test_a_clean_worktree_and_its_merged_branch_are_removed(tool_use, run_hook, repo):
    # Arrange
    worktree = _worktree(repo, "clean", "-b", "worktree-clean")

    # Act
    result = _remove(tool_use, run_hook, worktree.root)

    # Assert
    assert result.code == 0
    assert not worktree.root.exists()
    assert _branches(repo) == ["main"]
    assert repo.git("worktree", "list", "--porcelain").count("worktree ") == 1


def test_a_worktree_with_uncommitted_work_is_kept(tool_use, run_hook, repo, fake):
    # Arrange
    worktree = _worktree(repo, "dirty", "-b", "worktree-dirty")
    worktree.write("README.md", fake.paragraph())

    # Act
    result = _remove(tool_use, run_hook, worktree.root)

    # Assert
    assert result.code == 2
    assert "kept" in result.stderr
    assert worktree.root.is_dir()


def test_an_unmerged_branch_survives_its_worktree(tool_use, run_hook, repo, fake):
    # Arrange
    worktree = _worktree(repo, "ahead", "-b", "worktree-ahead")
    worktree.stage("new.txt", fake.sentence())
    worktree.commit()

    # Act
    result = _remove(tool_use, run_hook, worktree.root)

    # Assert
    assert result.code == 0
    assert not worktree.root.exists()
    assert _branches(repo) == ["main", "worktree-ahead"]
    assert "kept branch worktree-ahead" in result.stderr


def test_a_detached_worktree_is_removed(tool_use, run_hook, repo):
    # Arrange
    worktree = _worktree(repo, "detached", "--detach")

    # Act
    result = _remove(tool_use, run_hook, worktree.root)

    # Assert
    assert result.code == 0
    assert not worktree.root.exists()


def test_a_path_that_is_already_gone_is_a_success(tool_use, run_hook, tmp_path):
    # Arrange
    missing = tmp_path / "repo-gone"

    # Act
    result = _remove(tool_use, run_hook, missing)

    # Assert
    assert (result.code, result.stderr) == (0, "")


def test_a_folder_outside_any_repository_is_refused(tool_use, run_hook, tmp_path):
    # Arrange
    folder = tmp_path / "plain"
    folder.mkdir()

    # Act
    result = _remove(tool_use, run_hook, folder)

    # Assert
    assert result.code == 2
    assert "not inside a git repository" in result.stderr


def test_a_payload_without_a_path_is_refused(tool_use, run_hook):
    # Arrange
    payload = tool_use("", hook_event_name="WorktreeRemove")

    # Act
    result = run_hook(HOOK, payload, env=isolated_git_env())

    # Assert
    assert result.code == 2
    assert "worktree_path" in result.stderr


def test_the_main_worktree_is_never_removed(tool_use, run_hook, repo):
    # Arrange
    main = repo.root

    # Act
    result = _remove(tool_use, run_hook, main)

    # Assert
    assert result.code == 2
    assert "kept" in result.stderr
    assert (main / "README.md").is_file()


def test_a_folder_that_is_not_a_worktree_is_kept(tool_use, run_hook, repo, fake):
    # Arrange
    folder = repo.root / fake.word()
    folder.mkdir()

    # Act
    result = _remove(tool_use, run_hook, folder)

    # Assert
    assert result.code == 2
    assert "kept" in result.stderr
    assert folder.is_dir()
