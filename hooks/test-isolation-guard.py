#!/usr/bin/env python3
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _lib.guard_runner import Edit, Finding, GuardSpec, run_guard  # noqa: E402
from _lib.test_isolation_detectors import applies_to, find  # noqa: E402

WHY = (
    "A test shares its database, cache, clock and scheduler with the other tests in\n"
    "its file, with every file in the same worker, with parallel workers, and with\n"
    "whatever a crashed run left behind. A whole-table write or read, a row shared\n"
    "from beforeAll, a fixed wait, a wall-clock budget or a retry makes the result\n"
    "depend on what else ran and how fast the runner was. See\n"
    "~/.claude/standards/testing.md, Data Ownership and Deterministic Tests."
)

FIX = (
    "  - Each test creates the rows it uses and deletes them by the ids it created.\n"
    "  - Primary keys and unique values come from randomUUID, never from the seed.\n"
    "  - Code that reads or writes a whole table gets a database of its own.\n"
    "  - Replace a fixed wait with the event or state it waits for, or a bounded poll.\n"
    "  - Replace a wall-clock bound with a fake clock moved to the instant.\n"
    "  - Remove retries; a test that needs one has a cause to fix."
)

BYPASS_WHEN = (
    "The flagged text is test data rather than an operation, such as SQL a parser is\n"
    "tested on, or the test owns a database no other test touches."
)


def _find(edit: Edit) -> tuple[Finding, ...]:
    return find(edit)


SPEC = GuardSpec(
    hook_id="test-isolation-guard",
    env_disable="TEST_ISOLATION_DISABLE",
    rule_anchor="standards/testing.md#data-ownership-strict",
    intro="Test code that depends on other tests, on order, or on runner speed:",
    why=WHY,
    fix=FIX,
    bypass_when=BYPASS_WHEN,
    safety="the test passes or fails depending on what else ran and how loaded the runner was.",
    reason="test isolation",
    applies_to=applies_to,
    find=_find,
)


if __name__ == "__main__":
    sys.exit(run_guard(SPEC))
