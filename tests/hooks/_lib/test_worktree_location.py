from __future__ import annotations

import json
import sys
import zlib
from pathlib import Path

import pytest
from faker import Faker

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _lib.worktree_location import (  # noqa: E402
    REMOVE_TIMEOUT_S,
    is_sibling,
    main_root,
    run_git,
    safe_name,
    sibling_path,
)
from git_repo_fixture import new_git_repo  # noqa: E402

SETTINGS = Path(__file__).resolve().parents[3] / "settings.json"


@pytest.fixture
def fake(request: pytest.FixtureRequest) -> Faker:
    generator = Faker()
    generator.seed_instance(zlib.crc32(request.node.name.encode()))
    return generator


def test_safe_name_replaces_every_character_outside_letters_digits_underscore_and_dash() -> (
    None
):
    # Arrange
    branch = "feat/ENG-12 login.v2"

    # Act
    name = safe_name(branch)

    # Assert
    assert name == "feat-ENG-12-login-v2"


def test_sibling_path_sits_beside_the_root_with_the_repo_name_prefix(
    tmp_path: Path, fake: Faker
) -> None:
    # Arrange
    root = tmp_path / fake.slug()

    # Act
    path = sibling_path(root, "fix/crash")

    # Assert
    assert path == tmp_path / f"{root.name}-fix-crash"


def test_main_root_of_the_main_worktree_is_its_top_level(tmp_path: Path) -> None:
    # Arrange
    repo = new_git_repo(tmp_path)

    # Act
    root = main_root(str(repo.root))

    # Assert
    assert root == repo.root.resolve()


def test_main_root_inside_a_linked_worktree_is_the_main_worktree(
    tmp_path: Path, fake: Faker
) -> None:
    # Arrange
    repo = new_git_repo(tmp_path)
    repo.stage("README.md", fake.sentence())
    repo.commit()
    linked = tmp_path / f"repo-{fake.slug()}"
    repo.git("worktree", "add", "-q", "-b", fake.slug(), str(linked))

    # Act
    root = main_root(str(linked))

    # Assert
    assert root == repo.root.resolve()


def test_main_root_outside_any_repository_is_none(tmp_path: Path) -> None:
    # Arrange
    folder = tmp_path / "plain"
    folder.mkdir()

    # Act
    root = main_root(str(folder))

    # Assert
    assert root is None


def test_main_root_is_none_when_git_cannot_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    monkeypatch.setenv("PATH", str(tmp_path))

    # Act
    root = main_root(str(tmp_path))

    # Assert
    assert root is None


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        ("shop-feat-login", True),
        ("shop-ENG_42", True),
        ("shop-", False),
        ("shop-feat.login", False),
        ("other-feat", False),
        ("shop", False),
    ],
)
def test_is_sibling_accepts_only_the_repo_name_dash_suffix_layout(
    tmp_path: Path, candidate: str, expected: bool
) -> None:
    # Arrange
    root = tmp_path.resolve() / "shop"

    # Act
    verdict = is_sibling(tmp_path / candidate, root)

    # Assert
    assert verdict is expected


def test_is_sibling_rejects_a_matching_name_in_another_folder(tmp_path: Path) -> None:
    # Arrange
    root = tmp_path.resolve() / "shop"

    # Act
    verdict = is_sibling(tmp_path / "nested" / "shop-feat", root)

    # Assert
    assert verdict is False


def test_is_sibling_resolves_dot_segments_before_comparing(tmp_path: Path) -> None:
    # Arrange
    root = tmp_path.resolve() / "shop"
    root.mkdir()

    # Act
    verdict = is_sibling(tmp_path / "shop" / ".." / "shop-feat", root)

    # Assert
    assert verdict is True


def test_run_git_past_its_timeout_reports_a_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    slow = tmp_path / "bin" / "git"
    slow.parent.mkdir()
    slow.write_text("#!/bin/sh\n/bin/sleep 5\n", encoding="utf-8")
    slow.chmod(0o755)
    monkeypatch.setenv("PATH", str(slow.parent))

    # Act
    done = run_git(str(tmp_path), "fetch", timeout=0.2)

    # Assert
    assert (done.returncode, done.stderr) == (124, "timed out after 0.2 s")


def test_run_git_without_git_on_the_path_reports_it_did_not_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    monkeypatch.setenv("PATH", str(tmp_path))

    # Act
    done = run_git(str(tmp_path), "status")

    # Assert
    assert done.returncode == 127
    assert done.stderr.startswith("git did not start:")


def _remove_hook_timeout() -> float:
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    entries = settings["hooks"]["WorktreeRemove"]
    return next(
        float(hook["timeout"])
        for entry in entries
        for hook in entry["hooks"]
        if "worktree-remove.py" in hook["command"]
    )


def test_a_worktree_removal_waits_for_a_slow_synced_delete_inside_the_hook_timeout() -> (
    None
):
    # Arrange
    removal_limit_s = 1800.0

    # Act
    hook_timeout_s = _remove_hook_timeout()

    # Assert
    assert REMOVE_TIMEOUT_S == removal_limit_s
    assert hook_timeout_s > REMOVE_TIMEOUT_S
