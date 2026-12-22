from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from _helpers.hook_assertions import assert_allowed, assert_blocked

HOOK = "test-isolation-push-gate"
TEST_FILE = "tests/test_orders.py"
TEST_TEXT = "def test_totals():\n    assert 2 + 2 == 4\n"


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return done.stdout.strip()


def _commit(root: Path, files: dict[str, str | None], message: str) -> None:
    for name, text in files.items():
        target = root / name
        if text is None:
            _git(root, "rm", "-q", name)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        _git(root, "add", name)
    _git(root, "commit", "-q", "-m", message)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    root = tmp_path / "project"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, timeout=30)
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    for key, value in (
        ("user.name", "Octo Cat"),
        ("user.email", "octocat@example.invalid"),
        ("commit.gpgsign", "false"),
    ):
        _git(root, "config", key, value)
    _commit(
        root,
        {"README.md": "# Project\n", "tests/test_base.py": TEST_TEXT},
        "chore: start",
    )
    _git(root, "remote", "add", "origin", str(remote))
    _git(root, "push", "-q", "origin", "main")
    return root


def _prove(root: Path, name: str, text: str) -> None:
    record = root / ".git" / "test-isolation-proof.json"
    entry = {
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "runner": "pytest",
        "provedAt": "2026-12-15T20:00:00Z",
    }
    record.write_text(json.dumps({name: entry}), encoding="utf-8")


def _push(tool_use, root: Path):
    return tool_use(
        "Bash", {"command": f"git -C {root} push origin main"}, cwd=str(root)
    )


def test_blocks_a_push_whose_changed_test_has_no_proof(repo, tool_use, run_hook):
    # Arrange
    _commit(repo, {TEST_FILE: TEST_TEXT}, "test: cover totals")

    # Act
    result = run_hook(HOOK, _push(tool_use, repo))

    # Assert
    _code, stderr = assert_blocked(result, TEST_FILE)
    assert "tools/test-isolation-proof.py" in stderr


def test_allows_a_push_whose_changed_test_was_proved_on_this_content(
    repo, tool_use, run_hook
):
    # Arrange
    _commit(repo, {TEST_FILE: TEST_TEXT}, "test: cover totals")
    _prove(repo, TEST_FILE, TEST_TEXT)

    # Act
    result = run_hook(HOOK, _push(tool_use, repo))

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_blocks_when_the_test_changed_after_its_proof(repo, tool_use, run_hook):
    # Arrange
    _prove(repo, TEST_FILE, TEST_TEXT)
    _commit(
        repo,
        {TEST_FILE: TEST_TEXT + "\n\ndef test_more():\n    assert True is True\n"},
        "test: more",
    )

    # Act
    result = run_hook(HOOK, _push(tool_use, repo))

    # Assert
    assert_blocked(result, TEST_FILE)


@pytest.mark.parametrize(
    "files",
    [{"src/orders.py": "TOTAL = 4\n"}, {"tests/test_base.py": None}],
    ids=["no test changed", "test deleted"],
)
def test_allows_a_push_with_nothing_left_to_prove(repo, tool_use, run_hook, files):
    # Arrange
    _commit(repo, files, "chore: change")

    # Act
    result = run_hook(HOOK, _push(tool_use, repo))

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_ignores_commands_that_do_not_push(repo, tool_use, run_hook):
    # Arrange
    _commit(repo, {TEST_FILE: TEST_TEXT}, "test: cover totals")

    # Act
    result = run_hook(
        HOOK, tool_use("Bash", {"command": f"git -C {repo} status"}, cwd=str(repo))
    )

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_an_unreadable_repository_blocks(tmp_path, tool_use, run_hook):
    # Arrange
    missing = tmp_path / "gone"

    # Act
    result = run_hook(
        HOOK,
        tool_use(
            "Bash", {"command": f"git -C {missing} push origin main"}, cwd=str(tmp_path)
        ),
    )

    # Assert
    assert_blocked(result, "could not read the outgoing commits")


def test_disable_variable_lets_the_push_through(repo, tool_use, run_hook):
    # Arrange
    _commit(repo, {TEST_FILE: TEST_TEXT}, "test: cover totals")

    # Act
    result = run_hook(
        HOOK, _push(tool_use, repo), env={"TEST_ISOLATION_PROOF_DISABLE": "1"}
    )

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_profile_disable_short_circuits(repo, tool_use, run_hook):
    # Arrange
    _commit(repo, {TEST_FILE: TEST_TEXT}, "test: cover totals")

    # Act
    result = run_hook(HOOK, _push(tool_use, repo), env={"CLAUDE_DISABLED_HOOKS": HOOK})

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_git_missing_from_path_blocks(repo, tool_use, run_hook, tmp_path):
    # Arrange
    _commit(repo, {TEST_FILE: TEST_TEXT}, "test: cover totals")

    # Act
    result = run_hook(
        HOOK, _push(tool_use, repo), env={"PATH": str(tmp_path / "empty")}
    )

    # Assert
    assert_blocked(result, "could not read the outgoing commits")


def test_a_branch_delete_has_nothing_to_prove(repo, tool_use, run_hook):
    # Arrange
    _commit(repo, {TEST_FILE: TEST_TEXT}, "test: cover totals")

    # Act
    result = run_hook(
        HOOK,
        tool_use(
            "Bash",
            {"command": f"git -C {repo} push origin --delete feature"},
            cwd=str(repo),
        ),
    )

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_ignores_tools_other_than_bash(repo, tool_use, run_hook):
    # Arrange
    payload = tool_use(
        "Write", {"file_path": str(repo / "notes.md"), "content": "git push"}
    )

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_blocks_from_another_folder_and_says_to_push_again(
    repo, tool_use, run_hook, tmp_path
):
    # Arrange
    _commit(repo, {TEST_FILE: TEST_TEXT}, "test: cover totals")
    command = f'date | tail -1; cd "{repo}" && git push origin main'

    # Act
    result = run_hook(HOOK, tool_use("Bash", {"command": command}, cwd=str(tmp_path)))

    # Assert
    _code, stderr = assert_blocked(result, TEST_FILE)
    assert "--runner other" in stderr
    assert "never hand it or a later push to the user" in stderr


def test_allows_a_javascript_fixture_that_holds_no_test(repo, tool_use, run_hook):
    # Arrange
    fixture = "export const ok = (value) => /^a/.test(value)\n"
    _commit(repo, {"src/__tests__/fixtures/fakeRecord.ts": fixture}, "test: add fake")

    # Act
    result = run_hook(HOOK, _push(tool_use, repo))

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_blocks_a_javascript_file_that_calls_a_test(repo, tool_use, run_hook):
    # Arrange
    name = "src/__tests__/orders.ts"
    _commit(repo, {name: "it.each([1])('adds', () => {})\n"}, "test: cover orders")

    # Act
    result = run_hook(HOOK, _push(tool_use, repo))

    # Assert
    _code, stderr = assert_blocked(result, name)
    assert "Changed test files with no proof" in stderr
