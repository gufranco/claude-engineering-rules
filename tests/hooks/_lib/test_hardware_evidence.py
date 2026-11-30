from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.hardware_actions import hardware_actions  # noqa: E402
from _lib.hardware_evidence import (  # noqa: E402
    UNNAMED_DEVICE,
    artifacts,
    device,
)


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("esptool.py --port COM3 chip_id", "COM3"),
        ("esptool.py chip_id", UNNAMED_DEVICE),
        ("ESPPORT=/dev/ttyUSB7 esptool.py chip_id", "/dev/ttyUSB7"),
        ("picocom -b 115200 /dev/ttyACM1", "/dev/ttyACM1"),
    ],
)
def test_the_device_is_the_one_the_command_names(tmp_path, command, expected):
    # Arrange
    action = hardware_actions(command, str(tmp_path))[0]

    # Act
    found = device(action)

    # Assert
    assert found == expected


def test_a_missing_argument_file_names_no_artifact(tmp_path):
    # Arrange
    action = hardware_actions("esptool.py chip_id @absent", str(tmp_path))[0]

    # Act
    found = artifacts(action)

    # Assert
    assert found == ()
