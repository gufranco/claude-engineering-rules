from __future__ import annotations

import pytest
from _helpers.hook_assertions import assert_allowed, assert_blocked

HOOK = "conventional-commits"


@pytest.mark.parametrize(
    "command",
    [
        's="fix: handle a null user"; echo ${#s}; git commit -m "$s"',
        "SUBJ='docs: name the \\$HOME default' && git commit -m \"${SUBJ}\"",
        'export s="fix: handle a null user" && git commit -m "$s" -m "Because."',
    ],
)
def test_a_subject_held_in_a_variable_is_read(tool_use, run_hook, command):
    # Arrange
    payload = tool_use("Bash", {"command": command})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


def test_a_long_subject_held_in_a_variable_is_blocked(tool_use, run_hook):
    # Arrange
    command = f's="fix: {"a" * 60}"; git commit -m "$s"'
    payload = tool_use("Bash", {"command": command})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, "Commit subject line is 65 characters")


def test_a_variable_assigned_nowhere_is_blocked(tool_use, run_hook):
    # Arrange
    payload = tool_use("Bash", {"command": 'git commit -m "$subject"'})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, "does not follow conventional commit format")
