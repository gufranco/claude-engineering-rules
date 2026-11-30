from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _helpers.raising import raising  # noqa: E402

from _lib import hardware_repository  # noqa: E402
from _lib.hardware_repository import (  # noqa: E402
    hardware_files,
    hdl_files,
    is_hardware_repository,
)


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=30)
    return tmp_path


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("rtl/top.sv", ""),
        ("rtl/top.vhd", ""),
        ("rtl/top.v", "`timescale 1ns/1ps\nmodule top (input clk);\nendmodule\n"),
        ("sdkconfig.defaults", "CONFIG_X=y\n"),
        ("firmware/sdkconfig.defaults", "CONFIG_X=y\n"),
    ],
)
def test_hdl_or_an_esp_idf_project_makes_a_hardware_repository(checkout, name, text):
    # Arrange
    path = checkout / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")

    # Act
    result = is_hardware_repository(checkout)

    # Assert
    assert result is True


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("src/proof.v", "Theorem id : forall A, A -> A.\nProof. auto. Qed.\n"),
        ("src/main.v", "fn main() {\n\tprintln('hi')\n}\n"),
        ("src/index.ts", "export {}\n"),
    ],
)
def test_a_repository_without_either_is_not_a_hardware_one(checkout, name, text):
    # Arrange
    path = checkout / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")

    # Act
    result = is_hardware_repository(checkout)

    # Assert
    assert result is False


def test_a_verilog_file_that_cannot_be_read_proves_nothing(checkout):
    # Arrange
    path = checkout / "top.v"
    path.write_text("module top; endmodule\n", encoding="utf-8")
    path.chmod(0)

    # Act
    result = hdl_files(checkout, ("top.v",))

    # Assert
    assert result == ()


def test_a_git_that_does_not_start_lists_no_file(checkout, monkeypatch):
    # Arrange
    failure = raising(OSError("no git"))
    monkeypatch.setattr(hardware_repository.subprocess, "run", failure)

    # Act
    result = hardware_files(checkout)

    # Assert
    assert result == ()
