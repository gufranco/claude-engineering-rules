from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _helpers.raising import raising  # noqa: E402

from _lib import release_surface  # noqa: E402
from _lib.release_surface import (  # noqa: E402
    SurfaceError,
    SurfaceKind,
    forbidding_policy,
    origin_repository,
    publishes,
    surface_actions,
    workflow_text,
)


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=30)
    return tmp_path


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("git@github.com:acme/board.git", "acme/board"),
        ("https://github.com/acme/board", "acme/board"),
        ("https://github.com/acme/board/", "acme/board"),
        ("ssh://git@host/acme/board.git", "acme/board"),
    ],
)
def test_the_origin_names_the_repository(checkout, url, expected):
    # Arrange
    subprocess.run(
        ["git", "-C", str(checkout), "remote", "add", "origin", url],
        check=True,
        timeout=30,
    )

    # Act
    found = origin_repository(str(checkout))

    # Assert
    assert found == expected


def test_a_git_that_does_not_start_reads_as_no_repository(checkout, monkeypatch):
    # Arrange
    monkeypatch.setattr(release_surface.subprocess, "run", raising(OSError("no git")))

    # Act
    found = origin_repository(str(checkout))

    # Assert
    assert found == ""


def test_a_workflow_that_is_not_text_stops_the_check(tmp_path):
    # Arrange
    folder = tmp_path / ".github" / "workflows"
    folder.mkdir(parents=True)
    (folder / "ship.yml").write_bytes(b"\xff\xfe\x00")

    # Act
    with pytest.raises(SurfaceError) as raised:
        workflow_text(tmp_path, "ship.yml")

    # Assert
    assert str(raised.value).startswith("ship.yml could not be read")


def test_an_unknown_workflow_counts_as_publishing(tmp_path):
    # Arrange
    name = "absent.yml"

    # Act
    result = publishes(tmp_path, name)

    # Assert
    assert result is True


def test_a_rule_wrapped_over_two_lines_is_one_statement(checkout):
    # Arrange
    rule = "- Never move a\n  release tag.\n- Other.\n"
    (checkout / "CLAUDE.md").write_text(rule, encoding="utf-8")

    # Act
    found = forbidding_policy(str(checkout))

    # Assert
    assert found == "CLAUDE.md"


def test_one_command_line_can_carry_several_actions(checkout):
    # Arrange
    command = "gh secret set OTA_KEY; gh workflow run ship.yml"

    # Act
    found = surface_actions(command, str(checkout))

    # Assert
    assert [action.kind for action in found] == [
        SurfaceKind.CONFIG,
        SurfaceKind.DISPATCH,
    ]
