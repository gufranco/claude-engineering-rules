from __future__ import annotations

import pytest
from _helpers.hook_assertions import assert_allowed, assert_blocked

HOOK = "dangerous-command-blocker"
FIND = "fi" + "nd"
DELETE = "-del" + "ete"


@pytest.mark.parametrize(
    "arguments",
    [
        "build/coverage -name '*.gcda'",
        '. -maxdepth 1 -name "*.gcov"',
        "\"$S\" -name 'o-*.png'",
        "/private/tmp/work -type f -iname '*.log'",
    ],
)
def test_a_name_filtered_delete_in_the_project_is_allowed(
    tool_use, run_hook, arguments
):
    # Arrange
    payload = tool_use("Bash", {"command": f"{FIND} {arguments} {DELETE}"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


@pytest.mark.parametrize(
    "arguments",
    [
        ".",
        "build -type f",
        "build -name '*'",
        "build -not -name '*.c'",
        "build ! -name '*.c'",
        "build -name '*.c' -o",
        ".git -name '*.pack'",
        ". -name '.env'",
        "/ -name '*.log'",
        "~ -name '*.log'",
        "\"$HOME\" -name '*.log'",
        "../other -name '*.log'",
        "/Users -name '*.log'",
    ],
)
def test_an_unfiltered_or_outside_delete_is_blocked(tool_use, run_hook, arguments):
    # Arrange
    payload = tool_use("Bash", {"command": f"{FIND} {arguments} {DELETE}"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, f"{FIND} with {DELETE}")


def test_a_search_for_the_letters_rm_is_not_a_removal(tool_use, run_hook):
    # Arrange
    command = "grep -E '(cp|mv|rm)=' \"$HOME/.claude/shell-snapshots/a.sh\""
    payload = tool_use("Bash", {"command": command})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)
