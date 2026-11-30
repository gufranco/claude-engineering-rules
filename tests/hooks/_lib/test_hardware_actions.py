from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.hardware_actions import hardware_actions, severity  # noqa: E402
from _lib.hardware_tools import ActionKind  # noqa: E402


@pytest.mark.parametrize(
    ("command", "kind"),
    [
        ("otatool.py", None),
        ("espefuse.py", None),
        ("openocd", None),
        ("esptool.py image-info app.bin", None),
        ("esptool.py unknown-verb", ActionKind.CONTACT),
        ("esptool.py erase_region 0 4096", ActionKind.CONTACT),
        ("parttool.py write_partition --input a.bin", ActionKind.WRITE),
        ("idf.py app-flash", ActionKind.WRITE),
        ("idf.py erase-flash flash", ActionKind.FORBIDDEN),
        ("openocd -c 'flash erase_sector 0 0 last'", ActionKind.FORBIDDEN),
        ("uv run esptool.py chip_id", ActionKind.CONTACT),
        ("uv", None),
    ],
)
def test_a_command_is_classified_by_what_it_does_to_the_board(tmp_path, command, kind):
    # Arrange
    cwd = str(tmp_path)

    # Act
    found = hardware_actions(command, cwd)

    # Assert
    assert [action.kind for action in found] == ([kind] if kind else [])


def test_the_worst_action_outranks_the_others(tmp_path):
    # Arrange
    command = "esptool.py chip_id; esptool.py erase_flash; idf.py flash"

    # Act
    worst = max(hardware_actions(command, str(tmp_path)), key=severity)

    # Assert
    assert worst.kind is ActionKind.FORBIDDEN


def test_a_script_calling_a_script_is_followed(tmp_path):
    # Arrange
    (tmp_path / "outer.sh").write_text("./inner.sh\n", encoding="utf-8")
    (tmp_path / "inner.sh").write_text("esptool.py chip_id\n", encoding="utf-8")

    # Act
    found = hardware_actions("bash -e outer.sh", str(tmp_path))

    # Assert
    assert [action.tool for action in found] == ["esptool"]


def test_a_program_that_is_not_a_shell_script_is_not_read(tmp_path):
    # Arrange
    (tmp_path / "tool").write_bytes(b"\x7fELF esptool.py erase_flash")

    # Act
    found = hardware_actions("./tool", str(tmp_path))

    # Assert
    assert found == ()


def test_a_script_is_recognised_by_its_first_line(tmp_path):
    # Arrange
    text = "#!/usr/bin/env bash\nesptool.py chip_id\n"
    (tmp_path / "tool").write_text(text, encoding="utf-8")

    # Act
    found = hardware_actions("./tool", str(tmp_path))

    # Assert
    assert [action.kind for action in found] == [ActionKind.CONTACT]


def test_a_shell_with_no_script_runs_nothing(tmp_path):
    # Arrange
    command = "bash -l"

    # Act
    found = hardware_actions(command, str(tmp_path))

    # Assert
    assert found == ()
