from __future__ import annotations

import json

from _helpers.hook_assertions import assert_allowed, assert_blocked

HOOK = "test-isolation-guard"
TEST_PATH = "/repo/backend/api/__tests__/feed.integration.test.ts"
WHOLE_TABLE_DELETE = (
    "afterEach(async () => {\n  await getDatabase().delete(schema.post);\n});\n"
)
SCOPED_DELETE = (
    "afterEach(async () => {\n"
    "  await getDatabase().delete(schema.post).where(inArray(schema.post.id, ids));\n"
    "});\n"
)


def test_blocks_a_whole_table_delete_written_into_a_test(tool_use, run_hook):
    # Arrange
    payload = tool_use("Write", {"file_path": TEST_PATH, "content": WHOLE_TABLE_DELETE})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_blocked(result, "`delete(schema.post)` with no `where`")
    assert (
        "BLOCKED by test-isolation-guard" in stderr,
        "TEST_ISOLATION_DISABLE" in stderr,
    ) == (True, True)


def test_blocks_a_retry_added_by_an_edit(tool_use, run_hook):
    # Arrange
    payload = tool_use(
        "Edit",
        {
            "file_path": TEST_PATH,
            "old_string": "describe(",
            "new_string": "jest.retryTimes(2);\ndescribe(",
        },
    )

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, "test retries turn a failure into a pass")


def test_blocks_a_fixed_wait_in_one_edit_of_a_multiedit(tool_use, run_hook):
    # Arrange
    edits = [
        {"old_string": "a", "new_string": "const ready = true;"},
        {
            "old_string": "b",
            "new_string": "it('waits', async () => {\n  await sleep(300);\n});",
        },
    ]
    payload = tool_use("MultiEdit", {"file_path": TEST_PATH, "edits": edits})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, "a fixed 300 ms wait")


def test_allows_a_delete_scoped_to_the_rows_the_test_created(tool_use, run_hook):
    # Arrange
    payload = tool_use("Write", {"file_path": TEST_PATH, "content": SCOPED_DELETE})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_ignores_production_code(tool_use, run_hook):
    # Arrange
    payload = tool_use(
        "Write",
        {
            "file_path": "/repo/backend/api/services/feedPurge.ts",
            "content": WHOLE_TABLE_DELETE,
        },
    )

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_hands_an_advisory_finding_to_the_model_without_blocking(tool_use, run_hook):
    # Arrange
    payload = tool_use(
        "Write",
        {
            "file_path": TEST_PATH,
            "content": "afterEach(async () => {\n  await redis.flushdb();\n});\n",
        },
    )

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "a cache flush is safe only on a cache database this worker owns" in context


def test_disable_variable_lets_the_write_through(tool_use, run_hook):
    # Arrange
    payload = tool_use("Write", {"file_path": TEST_PATH, "content": WHOLE_TABLE_DELETE})

    # Act
    result = run_hook(HOOK, payload, env={"TEST_ISOLATION_DISABLE": "1"})

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_profile_disable_short_circuits(tool_use, run_hook):
    # Arrange
    payload = tool_use("Write", {"file_path": TEST_PATH, "content": WHOLE_TABLE_DELETE})

    # Act
    result = run_hook(HOOK, payload, env={"CLAUDE_DISABLED_HOOKS": HOOK})

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_unreadable_content_fails_closed(tool_use, run_hook):
    # Arrange
    payload = tool_use("Write", {"file_path": TEST_PATH, "content": 42})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(
        result,
        "Blocked: test-isolation-guard could not read its input: tool_input.content is not a string.",
    )
