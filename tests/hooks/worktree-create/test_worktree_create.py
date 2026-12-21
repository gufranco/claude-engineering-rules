from __future__ import annotations

import json
import sys
import zlib
from pathlib import Path

import pytest
from _helpers.hook_assertions import HookResult
from faker import Faker

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_lib"))

from git_repo_fixture import GitRepo, isolated_git_env, new_git_repo  # noqa: E402

HOOK = "worktree-create"


@pytest.fixture
def fake(request: pytest.FixtureRequest) -> Faker:
    generator = Faker()
    generator.seed_instance(zlib.crc32(request.node.name.encode()))
    return generator


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "home"
    (folder / ".claude").mkdir(parents=True)
    return folder


def _env(home: Path) -> dict[str, str]:
    return {**isolated_git_env(), "HOME": str(home)}


def _settings(home: Path, worktree: dict[str, object]) -> None:
    text = json.dumps({"worktree": worktree})
    (home / ".claude" / "settings.json").write_text(text, encoding="utf-8")


def _committed(parent: Path, fake: Faker) -> GitRepo:
    parent.mkdir(parents=True, exist_ok=True)
    repo = new_git_repo(parent)
    repo.stage("README.md", fake.sentence())
    repo.commit()
    return repo


def _clone(origin: GitRepo, parent: Path) -> GitRepo:
    parent.mkdir(parents=True)
    origin.git("clone", "-q", str(origin.root), str(parent / "shop"))
    return GitRepo(parent / "shop")


def _create(tool_use, run_hook, repo: Path, name: str, home: Path) -> HookResult:
    payload = tool_use("", hook_event_name="WorktreeCreate", cwd=str(repo), name=name)
    return run_hook(HOOK, payload, env=_env(home))


def _head(repo: GitRepo, ref: str = "HEAD") -> str:
    return repo.git("rev-parse", ref).strip()


def test_the_worktree_is_a_sibling_on_a_new_branch_from_the_fetched_default_branch(
    tool_use, run_hook, tmp_path, home, fake
):
    # Arrange
    origin = _committed(tmp_path / "origin", fake)
    clone = _clone(origin, tmp_path / "work")
    clone.stage("local.txt", fake.sentence())
    clone.commit()
    origin.stage("upstream.txt", fake.sentence())
    origin.commit()

    # Act
    result = _create(tool_use, run_hook, clone.root, "bold-oak", home)

    # Assert
    created = Path(result.stdout.strip().splitlines()[-1])
    assert (result.code, created) == (0, clone.root.resolve().parent / "shop-bold-oak")
    worktree = GitRepo(created)
    assert worktree.git("branch", "--show-current").strip() == "worktree-bold-oak"
    assert _head(worktree) == _head(origin)


def test_without_a_remote_the_worktree_starts_from_head(
    tool_use, run_hook, tmp_path, home, fake
):
    # Arrange
    repo = _committed(tmp_path, fake)

    # Act
    result = _create(tool_use, run_hook, repo.root, "calm-elk", home)

    # Assert
    created = Path(result.stdout.strip())
    assert result.code == 0
    assert _head(GitRepo(created)) == _head(repo)


def test_base_ref_head_in_the_user_settings_starts_from_local_head(
    tool_use, run_hook, tmp_path, home, fake
):
    # Arrange
    origin = _committed(tmp_path / "origin", fake)
    clone = _clone(origin, tmp_path / "work")
    clone.stage("local.txt", fake.sentence())
    clone.commit()
    _settings(home, {"baseRef": "head"})

    # Act
    result = _create(tool_use, run_hook, clone.root, "local-only", home)

    # Assert
    assert _head(GitRepo(Path(result.stdout.strip()))) == _head(clone)


def test_symlink_directories_from_the_user_settings_are_linked(
    tool_use, run_hook, tmp_path, home, fake
):
    # Arrange
    repo = _committed(tmp_path, fake)
    (repo.root / "node_modules").mkdir()
    _settings(home, {"symlinkDirectories": ["node_modules", "missing"]})

    # Act
    result = _create(tool_use, run_hook, repo.root, "linked", home)

    # Assert
    created = Path(result.stdout.strip())
    assert (created / "node_modules").resolve() == (
        repo.root / "node_modules"
    ).resolve()
    assert not (created / "missing").exists()


def test_project_settings_override_the_user_settings_and_local_overrides_both(
    tool_use, run_hook, tmp_path, home, fake
):
    # Arrange
    origin = _committed(tmp_path / "origin", fake)
    clone = _clone(origin, tmp_path / "work")
    clone.stage("local.txt", fake.sentence())
    clone.commit()
    (clone.root / "node_modules").mkdir()
    (clone.root / "vendor").mkdir()
    _settings(home, {"symlinkDirectories": ["node_modules"]})
    project = clone.root / ".claude"
    project.mkdir()
    (project / "settings.json").write_text(
        json.dumps({"worktree": {"symlinkDirectories": ["vendor"]}}), encoding="utf-8"
    )
    (project / "settings.local.json").write_text(
        json.dumps({"worktree": {"baseRef": "head"}}), encoding="utf-8"
    )

    # Act
    result = _create(tool_use, run_hook, clone.root, "layered", home)

    # Assert
    created = Path(result.stdout.strip())
    assert (created / "vendor").is_symlink()
    assert not (created / "node_modules").exists()
    assert _head(GitRepo(created)) == _head(clone)


def test_a_second_request_for_the_same_name_returns_the_existing_worktree(
    tool_use, run_hook, tmp_path, home, fake
):
    # Arrange
    repo = _committed(tmp_path, fake)
    first = _create(tool_use, run_hook, repo.root, "again", home)

    # Act
    second = _create(tool_use, run_hook, repo.root, "again", home)

    # Assert
    assert (second.code, second.stdout) == (0, first.stdout)


def test_an_existing_branch_is_checked_out_instead_of_recreated(
    tool_use, run_hook, tmp_path, home, fake
):
    # Arrange
    repo = _committed(tmp_path, fake)
    repo.git("branch", "worktree-kept")

    # Act
    result = _create(tool_use, run_hook, repo.root, "kept", home)

    # Assert
    worktree = GitRepo(Path(result.stdout.strip()))
    assert worktree.git("branch", "--show-current").strip() == "worktree-kept"


def test_a_folder_already_at_the_sibling_path_fails_with_the_git_error(
    tool_use, run_hook, tmp_path, home, fake
):
    # Arrange
    repo = _committed(tmp_path, fake)
    taken = repo.root.parent / "repo-taken"
    taken.mkdir()
    (taken / "file.txt").write_text(fake.sentence(), encoding="utf-8")

    # Act
    result = _create(tool_use, run_hook, repo.root, "taken", home)

    # Assert
    assert result.code == 2
    assert "already exists" in result.stderr


def test_outside_a_repository_creation_fails(tool_use, run_hook, tmp_path, home):
    # Arrange
    folder = tmp_path / "plain"
    folder.mkdir()

    # Act
    result = _create(tool_use, run_hook, folder, "nowhere", home)

    # Assert
    assert result.code == 2
    assert "no git repository" in result.stderr


def test_a_payload_without_a_name_fails(tool_use, run_hook, tmp_path, home, fake):
    # Arrange
    repo = _committed(tmp_path, fake)
    payload = tool_use("", hook_event_name="WorktreeCreate", cwd=str(repo.root))

    # Act
    result = run_hook(HOOK, payload, env=_env(home))

    # Assert
    assert result.code == 2
    assert "name" in result.stderr


def test_a_failed_fetch_starts_from_the_last_fetched_copy(
    tool_use, run_hook, tmp_path, home, fake
):
    # Arrange
    origin = _committed(tmp_path / "origin", fake)
    clone = _clone(origin, tmp_path / "work")
    clone.git("remote", "set-url", "origin", str(tmp_path / "gone"))

    # Act
    result = _create(tool_use, run_hook, clone.root, "offline", home)

    # Assert
    assert result.code == 0
    assert "fetch of origin/main failed" in result.stderr
    assert _head(GitRepo(Path(result.stdout.strip()))) == _head(origin)


@pytest.mark.parametrize(
    ("text", "warned"),
    [("{not json", True), ("[]", False), ('{"worktree": "head"}', False)],
)
def test_settings_that_are_not_a_worktree_object_are_ignored(
    tool_use, run_hook, tmp_path, home, fake, text, warned
):
    # Arrange
    repo = _committed(tmp_path, fake)
    (home / ".claude" / "settings.json").write_text(text, encoding="utf-8")

    # Act
    result = _create(tool_use, run_hook, repo.root, "plain", home)

    # Assert
    assert result.code == 0
    assert ("ignoring unreadable" in result.stderr) is warned
