from __future__ import annotations

import pytest
from _helpers.hook_assertions import assert_allowed, assert_blocked

HOOK = "banned-prose-chars"
DASH = chr(0x2014)
TICK = chr(0x2713)


@pytest.mark.parametrize(
    "command",
    [
        f"grep -n '{DASH}' README.md",
        f"command grep -E '{TICK}|failed' run.log | head -3",
        f"make test > run.log; rtk proxy rg '{TICK}' run.log",
        f"(rg -c '{TICK}' run.log)",
    ],
)
def test_a_search_pattern_may_name_a_banned_character(tool_use, run_hook, command):
    # Arrange
    payload = tool_use("Bash", {"command": command})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


@pytest.mark.parametrize(
    "command",
    [
        f"grep -c x a.md; echo 'a {DASH} b' >> a.md",
        f"grep -f - a.md <<'EOF'\na {DASH} b\nEOF",
    ],
)
def test_text_written_beside_a_search_is_still_checked(tool_use, run_hook, command):
    # Arrange
    payload = tool_use("Bash", {"command": command})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, "em dash")
