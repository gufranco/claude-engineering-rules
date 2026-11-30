from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.shell_expansion import MAX_DEPTH, expanded_commands  # noqa: E402

TOOL = "probe-tool"


@pytest.mark.parametrize(
    "command",
    [
        f"{TOOL} a",
        f"bash -c '{TOOL} a'",
        f'sudo sh -ec "{TOOL} a"',
        f"eval '{TOOL} a'",
        f"true && ({TOOL} a)",
        f"{{ {TOOL} a; }}",
        f"echo $({TOOL} a)",
        f"echo `{TOOL} a`",
        f"T={TOOL}; $T a",
        f"{TOOL} \\\n a",
        f"bash <<'EOF'\n{TOOL} a\nEOF",
        f"cat > f <<'EOF'\nx\nEOF\n{TOOL} a",
    ],
)
def test_a_nested_command_is_found(tmp_path, command):
    # Arrange
    cwd = str(tmp_path)

    # Act
    found = expanded_commands(command, cwd)

    # Assert
    assert (TOOL, "a") in [simple.words for simple in found]


def test_a_remote_command_is_found_after_its_host(tmp_path):
    # Arrange
    command = f"ssh host '{TOOL} a'"

    # Act
    found = expanded_commands(command, str(tmp_path))

    # Assert
    assert found[-1].words == ("host", TOOL, "a")


def test_a_directory_change_moves_the_commands_after_it(tmp_path):
    # Arrange
    command = f"cd build && {TOOL}"

    # Act
    found = expanded_commands(command, str(tmp_path))

    # Assert
    assert found[-1].cwd == str(tmp_path / "build")


def test_a_data_heredoc_is_kept_as_written_text(tmp_path):
    # Arrange
    command = f"cat > f.sh <<'EOF'\n{TOOL} a\nEOF"

    # Act
    found = expanded_commands(command, str(tmp_path))

    # Assert
    assert [simple.written.splitlines()[0] for simple in found if simple.written] == [
        f"{TOOL} a"
    ]


def test_an_interpreter_heredoc_is_kept_as_code(tmp_path):
    # Arrange
    command = "python3 - <<'EOF'\nimport x\nEOF"

    # Act
    found = expanded_commands(command, str(tmp_path))

    # Assert
    assert found[-1].code.splitlines()[0] == "import x"


def test_nesting_deeper_than_the_limit_is_not_followed(tmp_path):
    # Arrange
    depth = MAX_DEPTH + 2
    command = "eval " * depth + TOOL

    # Act
    found = expanded_commands(command, str(tmp_path))

    # Assert
    assert len(found) == MAX_DEPTH + 1
