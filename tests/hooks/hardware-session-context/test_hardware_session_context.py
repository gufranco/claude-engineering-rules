from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from _helpers.hook_assertions import HookResult, assert_allowed

HOOK = "hardware-session-context"


def _track(root: Path, **files: str) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "-f", "."], check=True, timeout=30)


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=30)
    return tmp_path


@pytest.fixture
def start(run_hook, checkout):
    def _run(**payload: object) -> HookResult:
        body = {"hook_event_name": "SessionStart", "cwd": str(checkout), **payload}
        return run_hook(HOOK, body)

    return _run


def _context(result: HookResult) -> str:
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "SessionStart"
    return str(output["additionalContext"])


def test_an_fpga_repository_is_told_its_standards_and_rules(start, checkout):
    # Arrange
    _track(
        checkout,
        **{
            "AGENTS.md": "x",
            "fpga/AGENTS.md": "x",
            "fpga/core/top.sv": "module top; endmodule\n",
            "fpga/core/outflow/core.hex": "00\n",
            ".gitattributes": "# vendor\nboard/** -text\nfpga/x.v text -text\n*.md text\n",
        },
    )

    # Act
    context = _context(start())

    # Assert
    assert "standards/rtl-fpga.md" in context
    assert "standards/bench-evidence.md" in context
    assert "standards/esp-idf.md" not in context
    assert "AGENTS.md, fpga/AGENTS.md" in context
    assert "fpga/core/outflow/core.hex" in context
    assert "any tracked file under fpga/core" in context
    assert "board/**, fpga/x.v" in context


def test_a_firmware_repository_is_told_the_firmware_standards(start, checkout):
    # Arrange
    _track(checkout, **{"fw/sdkconfig.defaults": "CONFIG_X=y\n"})

    # Act
    context = _context(start())

    # Assert
    assert "standards/esp-idf.md" in context
    assert "standards/rtl-fpga.md" not in context
    assert "AGENTS.md" not in context
    assert "-text" not in context


def test_a_session_started_in_a_subdirectory_sees_the_whole_repository(
    run_hook, checkout
):
    # Arrange
    _track(checkout, **{"fw/sdkconfig.defaults": "x", "docs/a.md": "x"})
    body = {"hook_event_name": "SessionStart", "cwd": str(checkout / "docs")}

    # Act
    result = run_hook(HOOK, body)

    # Assert
    assert "standards/embedded-c.md" in _context(result)


def test_a_web_repository_receives_no_text(start, checkout):
    # Arrange
    _track(checkout, **{"src/index.ts": "export {}\n", "AGENTS.md": "x"})

    # Act
    result = start()

    # Assert
    assert_allowed(result)
    assert result.stdout == ""


@pytest.mark.parametrize("cwd", ["", "/nonexistent"])
def test_a_session_outside_a_repository_receives_no_text(start, cwd):
    # Arrange
    payload = {"cwd": cwd}

    # Act
    result = start(**payload)

    # Assert
    assert_allowed(result)
    assert result.stdout == ""


def test_the_variable_switches_the_context_off(run_hook, checkout):
    # Arrange
    _track(checkout, **{"fw/sdkconfig.defaults": "x"})
    body = {"hook_event_name": "SessionStart", "cwd": str(checkout)}

    # Act
    result = run_hook(HOOK, body, env={"HARDWARE_SESSION_CONTEXT_DISABLE": "1"})

    # Assert
    assert result.stdout == ""
