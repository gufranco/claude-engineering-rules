from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.hardware_scripts import (  # noqa: E402
    MAX_SCRIPT_BYTES,
    ScriptUnreadableError,
    python_code,
    read_script,
    script_run,
    unwrapped,
)
from _lib.shell_expansion import SimpleCommand  # noqa: E402


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (("sudo", "-n", "tool"), ("tool",)),
        (("sudo", "-u", "root", "tool"), ("tool",)),
        (("timeout", "-k", "5", "60s", "tool", "a"), ("tool", "a")),
        (("env", "A=1", "nice", "-n", "5", "tool"), ("tool",)),
        (("sudo",), ()),
        (("tool",), ("tool",)),
    ],
)
def test_wrappers_are_removed(words, expected):
    # Arrange
    command = words

    # Act
    result = unwrapped(command)

    # Assert
    assert result == expected


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (("A=1", "bash", "-e", "run.sh", "x"), "run.sh"),
        (("sudo", "./run.sh"), "run.sh"),
        (("python3", "-W", "error", "tool.py"), "tool.py"),
        (("python3", "-m", "pkg.tool"), "pkg/tool.py"),
        (("uv", "run", "python", "tool.py"), "tool.py"),
        (("uv", "run", "--with", "x", "tool.py"), "tool.py"),
        (("uv", "sync"), None),
        (("python3", "-c", "pass"), None),
        (("python3", "-", "data.jsonl"), None),
        (("python3", "-I", "-", "data.jsonl"), None),
        (("uv", "run", "python", "-", "data.jsonl"), None),
        (("python3",), None),
        (("node", "tool.js"), "tool.js"),
        (("ls", "tool.py"), None),
        ((), None),
    ],
)
def test_the_script_a_command_runs_is_found(tmp_path, words, expected):
    # Arrange
    command = SimpleCommand(words, str(tmp_path))

    # Act
    run = script_run(command)

    # Assert
    assert (run.path if run else None) == (tmp_path / expected if expected else None)


def test_inline_code_is_the_word_after_the_flag():
    # Arrange
    commands = [("python3", "-c", "pass", "x"), ("python3", "a.py"), ("ruby", "-c")]

    # Act
    found = [python_code(words) for words in commands]

    # Assert
    assert found == ["pass", "", ""]


@pytest.mark.parametrize(
    ("name", "data", "expected"),
    [
        ("a.sh", b"echo\n", (True, False)),
        ("a", b"#!/usr/bin/env -S python3 -I\n", (False, True)),
        ("a", b"#!/bin/zsh\n", (True, False)),
        ("a.py", b"pass\n", (False, True)),
        ("a.rb", b"puts 1\n", (False, False)),
        ("a", b"#!\n", None),
        ("a", b"plain text\n", None),
        ("a", b"\x7fELF\0", None),
    ],
)
def test_a_script_is_typed_by_suffix_or_first_line(tmp_path, name, data, expected):
    # Arrange
    path = tmp_path / name
    path.write_bytes(data)

    # Act
    script = read_script(path)

    # Assert
    assert ((script.shell, script.python) if script else None) == expected


def test_a_script_too_large_to_read_whole_stops_the_command(tmp_path):
    # Arrange
    path = tmp_path / "a.py"
    path.write_bytes(b"x" * (MAX_SCRIPT_BYTES + 1))

    # Act
    with pytest.raises(ScriptUnreadableError) as raised:
        read_script(path)

    # Assert
    assert str(raised.value).endswith("larger than 1 MiB")


def test_a_large_data_file_is_not_a_script(tmp_path):
    # Arrange
    path = tmp_path / "session.jsonl"
    path.write_text("x" * ((1 << 20) + 1))

    # Act
    result = read_script(path)

    # Assert
    assert result is None
