from __future__ import annotations

import json
import os
import sys
import uuid
import zlib
from pathlib import Path

import pytest
from faker import Faker

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.temp_sweep import (  # noqa: E402
    DAY_S,
    Layout,
    layout_from,
    newest_mtime,
    plan,
    remove,
)

NOW = 1_900_000_000.0
DEAD_PID = 2**22 + 1


@pytest.fixture
def fake(request: pytest.FixtureRequest) -> Faker:
    generator = Faker()
    generator.seed_instance(zlib.crc32(request.node.name.encode()))
    return generator


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    found = layout_from(
        {
            "HOME": str(tmp_path / "home"),
            "TMPDIR": str(tmp_path / "T"),
            "CLAUDE_CODE_TMPDIR": str(tmp_path / "c"),
        },
        501,
    )
    for folder in (
        found.temp,
        found.claude_temp / "s",
        found.sessions,
        found.projects,
        found.home_temp,
    ):
        folder.mkdir(parents=True)
    return found


def _aged(path: Path, days: float, fake: Faker, is_dir: bool = True) -> Path:
    if is_dir:
        path.mkdir(parents=True)
        (path / "data.txt").write_text(fake.sentence(), encoding="utf-8")
    else:
        path.write_text(fake.sentence(), encoding="utf-8")
    stamp = NOW - days * DAY_S
    for item in [*path.rglob("*"), path]:
        os.utime(item, (stamp, stamp))
    return path


def _live_session(
    layout: Layout, session_id: str, scratch: str | None, pid: int
) -> None:
    record = {"pid": pid, "sessionId": session_id}
    (layout.sessions / f"{pid}.json").write_text(json.dumps(record), encoding="utf-8")
    if scratch is None:
        return
    project = layout.projects / "-project"
    project.mkdir(exist_ok=True)
    line = {"scratchpadDirectory": f"{layout.claude_temp}/s/{scratch}/scratchpad"}
    (project / f"{session_id}.jsonl").write_text(
        json.dumps(line, separators=(",", ":")), encoding="utf-8"
    )


def test_layout_defaults_to_tmp_when_no_temp_variable_is_set() -> None:
    # Arrange
    env = {"HOME": "/home/user"}

    # Act
    found = layout_from(env, 1000)

    # Assert
    assert found == Layout(
        Path("/tmp"),
        Path("/tmp/claude-1000"),
        Path("/home/user/.claude/sessions"),
        Path("/home/user/.claude/projects"),
        Path("/home/user/.cache/claude-tmp"),
    )


def test_newest_mtime_reads_two_levels_down(tmp_path: Path, fake: Faker) -> None:
    # Arrange
    root = _aged(tmp_path / "root", 30, fake)
    deep = root / "a" / "b.txt"
    deep.parent.mkdir()
    deep.write_text(fake.sentence(), encoding="utf-8")
    os.utime(deep, (NOW - DAY_S, NOW - DAY_S))
    os.utime(deep.parent, (NOW - 30 * DAY_S, NOW - 30 * DAY_S))

    # Act
    newest = newest_mtime(root)

    # Assert
    assert newest == NOW - DAY_S


def test_old_session_leftovers_are_planned_and_fresh_or_foreign_ones_are_kept(
    layout: Layout, fake: Faker
) -> None:
    # Arrange
    old_clone = _aged(layout.temp / "repo-analysis-Ab12Cd", 4, fake)
    _aged(layout.temp / "repo-analysis-Ef34Gh", 1, fake)
    old_python = _aged(layout.temp / "tmpab_12cd3", 8, fake, is_dir=False)
    _aged(layout.temp / "tmpab_12cd4", 6, fake)
    _aged(layout.temp / "com.apple.thing", 90, fake)
    old_scratch = _aged(layout.claude_temp / "s" / "111111111111", 8, fake)
    old_mount = _aged(layout.home_temp / "before-Ab12Cd", 4, fake)
    _aged(layout.home_temp / "after-Ef34Gh", 2, fake)

    # Act
    planned = plan(layout, NOW)

    # Assert
    assert sorted(planned) == sorted([old_clone, old_python, old_mount, old_scratch])


def test_a_live_session_keeps_its_scratch_and_task_folders(
    layout: Layout, fake: Faker
) -> None:
    # Arrange
    session = str(uuid.UUID(int=fake.random_int()))
    dead = str(uuid.UUID(int=fake.random_int() + 1))
    _live_session(layout, session, "222222222222", os.getpid())
    _live_session(layout, dead, "444444444444", DEAD_PID)
    kept_scratch = _aged(layout.claude_temp / "s" / "222222222222", 30, fake)
    kept_tasks = _aged(layout.claude_temp / "-project" / session, 30, fake)
    old_tasks = _aged(layout.claude_temp / "-project" / dead, 30, fake)

    # Act
    planned = plan(layout, NOW)

    # Assert
    assert old_tasks in planned
    assert kept_scratch not in planned
    assert kept_tasks not in planned


def test_scratch_folders_are_left_alone_when_a_live_session_scratch_is_unknown(
    layout: Layout, fake: Faker
) -> None:
    # Arrange
    _live_session(layout, str(uuid.UUID(int=fake.random_int())), None, os.getpid())
    scratch = _aged(layout.claude_temp / "s" / "333333333333", 30, fake)
    clone = _aged(layout.temp / "repo-analysis-Zz99Yy", 30, fake)

    # Act
    planned = plan(layout, NOW)

    # Assert
    assert planned == [clone]
    assert scratch.is_dir()


@pytest.mark.parametrize("record", ["{broken", '{"pid": "x"}', "[]"])
def test_an_unreadable_session_record_leaves_scratch_folders_alone(
    layout: Layout, fake: Faker, record: str
) -> None:
    # Arrange
    (layout.sessions / "9.json").write_text(record, encoding="utf-8")
    scratch = _aged(layout.claude_temp / "s" / "555555555555", 30, fake)

    # Act
    planned = plan(layout, NOW)

    # Assert
    assert scratch not in planned


def test_a_missing_temp_folder_plans_nothing(tmp_path: Path) -> None:
    # Arrange
    missing = str(tmp_path / "none")
    empty = layout_from(
        {"HOME": str(tmp_path), "TMPDIR": missing, "CLAUDE_CODE_TMPDIR": missing}, 501
    )

    # Act
    planned = plan(empty, NOW)

    # Assert
    assert planned == []


def test_remove_deletes_folders_and_files_and_reports_failures(
    tmp_path: Path, fake: Faker
) -> None:
    # Arrange
    folder = _aged(tmp_path / "gone-dir", 9, fake)
    loose = _aged(tmp_path / "gone-file", 9, fake, is_dir=False)
    locked = _aged(tmp_path / "locked" / "inner", 9, fake)
    locked.parent.chmod(0o500)

    # Act
    try:
        removed, failures = remove([folder, loose, locked])
    finally:
        locked.parent.chmod(0o700)

    # Assert
    assert (removed, len(failures)) == ([folder, loose], 1)
    assert not folder.exists() and not loose.exists()
    assert str(locked) in failures[0]


def test_a_session_whose_process_belongs_to_another_user_counts_as_live(
    layout: Layout, fake: Faker
) -> None:
    # Arrange
    session = str(uuid.UUID(int=fake.random_int()))
    _live_session(layout, session, "666666666666", 1)
    kept = _aged(layout.claude_temp / "-project" / session, 30, fake)

    # Act
    planned = plan(layout, NOW)

    # Assert
    assert kept not in planned


def test_a_transcript_without_a_scratch_path_leaves_scratch_folders_alone(
    layout: Layout, fake: Faker
) -> None:
    # Arrange
    session = str(uuid.UUID(int=fake.random_int()))
    _live_session(layout, session, None, os.getpid())
    project = layout.projects / "-project"
    project.mkdir()
    (project / f"{session}.jsonl").write_text(
        json.dumps({"cwd": "/"}), encoding="utf-8"
    )
    scratch = _aged(layout.claude_temp / "s" / "777777777777", 30, fake)

    # Act
    planned = plan(layout, NOW)

    # Assert
    assert scratch not in planned


def test_a_folder_whose_age_cannot_be_read_is_kept(
    layout: Layout, fake: Faker, capfd: pytest.CaptureFixture[str]
) -> None:
    # Arrange
    sealed = _aged(layout.temp / "repo-analysis-Qq11Ww", 30, fake)
    sealed.chmod(0o000)

    # Act
    try:
        planned = plan(layout, NOW)
    finally:
        sealed.chmod(0o700)

    # Assert
    assert planned == []
    assert "its age is unreadable" in capfd.readouterr().err
