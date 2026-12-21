from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import time
import zlib
from pathlib import Path

import pytest
from _helpers.cov_env import apply_coverage_env
from faker import Faker

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_lib"))

from git_repo_fixture import isolated_git_env, new_git_repo  # noqa: E402

HOOK = "temp-sweeper"
HOOK_PATH = Path(__file__).resolve().parents[3] / "hooks" / "temp-sweeper.py"
OLD_S = 30 * 86_400.0


@pytest.fixture
def fake(request: pytest.FixtureRequest) -> Faker:
    generator = Faker()
    generator.seed_instance(zlib.crc32(request.node.name.encode()))
    return generator


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    folders = {name: tmp_path / name for name in ("home", "T", "c")}
    for folder in folders.values():
        folder.mkdir()
    return {
        **isolated_git_env(),
        "HOME": str(folders["home"]),
        "TMPDIR": str(folders["T"]),
        "CLAUDE_CODE_TMPDIR": str(folders["c"]),
    }


def _cache(env: dict[str, str]) -> Path:
    return Path(env["HOME"]) / ".claude" / "cache"


def _old_clone(env: dict[str, str], fake: Faker) -> Path:
    clone = Path(env["TMPDIR"]) / "repo-analysis-Old123"
    clone.mkdir()
    (clone / "file.txt").write_text(fake.sentence(), encoding="utf-8")
    stamp = time.time() - OLD_S
    for item in (clone / "file.txt", clone):
        os.utime(item, (stamp, stamp))
    return clone


def _fresh_stamp(env: dict[str, str]) -> Path:
    _cache(env).mkdir(parents=True)
    stamp = _cache(env) / "temp-sweeper.stamp"
    stamp.touch()
    return stamp


def _sweep(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOK_PATH), "--sweep"],
        capture_output=True,
        text=True,
        env=apply_coverage_env(env),
        timeout=60,
        check=False,
    )


def test_a_due_sweep_writes_the_stamp_and_starts_in_the_background(
    tool_use, run_hook, env, tmp_path
):
    # Arrange
    payload = tool_use("", hook_event_name="SessionStart", cwd=str(tmp_path))

    # Act
    result = run_hook(HOOK, payload, env=env)

    # Assert
    assert (result.code, result.stdout) == (0, "")
    assert (_cache(env) / "temp-sweeper.stamp").is_file()
    assert (_cache(env) / "temp-sweeper.log").is_file()


def test_a_sweep_within_the_last_day_is_not_repeated(
    tool_use, run_hook, env, tmp_path, fake
):
    # Arrange
    stamp = _fresh_stamp(env)
    before = stamp.stat().st_mtime
    clone = _old_clone(env, fake)
    payload = tool_use("", hook_event_name="SessionStart", cwd=str(tmp_path))

    # Act
    result = run_hook(HOOK, payload, env=env)

    # Assert
    assert result.code == 0
    assert stamp.stat().st_mtime == before
    assert clone.is_dir()


def test_the_disable_variable_skips_everything(tool_use, run_hook, env, tmp_path):
    # Arrange
    payload = tool_use("", hook_event_name="SessionStart", cwd=str(tmp_path))

    # Act
    result = run_hook(HOOK, payload, env={**env, "TEMP_SWEEPER_DISABLE": "1"})

    # Assert
    assert result.code == 0
    assert not _cache(env).exists()


def test_worktree_metadata_of_a_deleted_folder_is_pruned(
    tool_use, run_hook, env, tmp_path, fake
):
    # Arrange
    repo = new_git_repo(tmp_path)
    repo.stage("README.md", fake.sentence())
    repo.commit()
    gone = tmp_path / "repo-gone"
    repo.git("worktree", "add", "-q", "--detach", str(gone))
    subprocess.run(["rm", "-rf", str(gone)], check=True, timeout=30)
    _fresh_stamp(env)
    payload = tool_use("", hook_event_name="SessionStart", cwd=str(repo.root))

    # Act
    result = run_hook(HOOK, payload, env=env)

    # Assert
    assert result.code == 0
    assert repo.git("worktree", "list", "--porcelain").count("worktree ") == 1


def test_the_sweep_removes_stale_session_leftovers_and_logs_them(env, fake):
    # Arrange
    clone = _old_clone(env, fake)

    # Act
    done = _sweep(env)

    # Assert
    assert done.returncode == 0
    assert not clone.exists()
    assert f"removed {clone}" in done.stdout


def test_a_leftover_that_cannot_be_deleted_is_logged_as_failed(env, fake):
    # Arrange
    clone = _old_clone(env, fake)
    locked = clone / "inner"
    locked.mkdir()
    (locked / "held.txt").write_text(fake.sentence(), encoding="utf-8")
    stamp = time.time() - OLD_S
    for item in (locked / "held.txt", locked, clone):
        os.utime(item, (stamp, stamp))
    locked.chmod(0o500)

    # Act
    try:
        done = _sweep(env)
    finally:
        locked.chmod(0o700)

    # Assert
    assert done.returncode == 0
    assert f"failed {clone}" in done.stdout


def test_a_sweep_already_running_makes_the_second_one_exit(env, fake):
    # Arrange
    clone = _old_clone(env, fake)
    _cache(env).mkdir(parents=True)
    lock_path = _cache(env) / "temp-sweeper.lock"

    # Act
    with lock_path.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        done = _sweep(env)

    # Assert
    assert done.returncode == 0
    assert clone.is_dir()
    assert "another sweep is running" in done.stdout
