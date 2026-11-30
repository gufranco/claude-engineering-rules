from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.hardware_classify import tool_use, worst  # noqa: E402
from _lib.hardware_tools import ActionKind  # noqa: E402


@pytest.mark.parametrize(
    ("words", "kind"),
    [
        (("ftdi_program.py", "core.bit", "-m", "jtag"), ActionKind.WRITE),
        (("ftdi_program.py",), ActionKind.PASSIVE),
        (("ftdi_program.py", "--erase"), ActionKind.FORBIDDEN),
        (("flashrom", "-r", "dump.img"), ActionKind.CONTACT),
        (("esptool.exe", "erase_flash"), ActionKind.FORBIDDEN),
        (("esptool.py", "erase_flash", "--help"), ActionKind.PASSIVE),
        (("vendor", "burn_key"), ActionKind.FORBIDDEN),
    ],
)
def test_a_tool_is_classified_by_its_arguments(words, kind):
    # Arrange
    command = words

    # Act
    used = tool_use(command)

    # Assert
    assert used is not None
    assert used[1] is kind


def test_a_command_without_a_hardware_tool_is_not_classified():
    # Arrange
    words = ("git", "status")

    # Act
    used = tool_use(words)

    # Assert
    assert used is None


def test_nothing_is_the_mildest_kind():
    # Arrange
    kinds: list[ActionKind] = []

    # Act
    result = worst(kinds)

    # Assert
    assert result is ActionKind.PASSIVE
