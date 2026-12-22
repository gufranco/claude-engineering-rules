from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from _helpers.hook_assertions import HookResult, assert_allowed, assert_blocked
from faker import Faker

HOOK = "release-surface-guard"
PREFIX = "$(gh auth token --user someone) "
AS_OWNER = f"GH_TOKEN={PREFIX}"
POLICY = """# Rules

1. Do not hand-edit, move, or reuse `vMAJOR.MINOR.PATCH` release
   tags. CI allocates them.
"""
RELEASE_WORKFLOW = """on: push
jobs:
  ship:
    steps:
      - run: gh release create "$TAG"
        env:
          KEY: ${{ secrets.BOARD_UNLOCK }}
          MODE: ${{ vars.BOARD_MODE }}
"""
CHECK_WORKFLOW = """on: push
jobs:
  test:
    steps:
      - run: make test
        env:
          KEY: ${{ secrets.COVERAGE_UPLOAD }}
"""
FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
answers = json.loads(os.environ["FAKE_GH_ANSWERS"])
if sys.argv[1:3] == ["auth", "token"]:
    print(answers["token"])
    sys.exit(answers.get("token_exit", 0))
assert os.environ["GH_TOKEN"] == answers["token"]
endpoint = sys.argv[2]
key = "contents" if "/contents/" in endpoint else "runs" if "/workflows/" in endpoint else "run"
if key not in answers:
    sys.exit(1)
print(json.dumps(answers[key]) if not isinstance(answers[key], str) else answers[key])
"""


def _git(root: Path, *args: str) -> None:
    isolated = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        timeout=30,
        capture_output=True,
        env={**os.environ, **isolated},
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    _git(root, "init", "-q")
    _git(root, "remote", "add", "origin", "git@github.com:acme/board.git")
    (root / "AGENTS.md").write_text(POLICY, encoding="utf-8")
    (workflows / "release.yml").write_text(RELEASE_WORKFLOW, encoding="utf-8")
    (workflows / "check.yml").write_text(CHECK_WORKFLOW, encoding="utf-8")
    return root


@pytest.fixture
def guard(tool_use, run_hook, project, tmp_path, faker: Faker):
    binaries = tmp_path / "bin"
    binaries.mkdir()
    fake = binaries / "gh"
    fake.write_text(FAKE_GH, encoding="utf-8")
    fake.chmod(0o755)
    token = faker.pystr(min_chars=20, max_chars=20)

    def _run(command: str, answers: dict[str, object] | None = None) -> HookResult:
        env = {
            "PATH": f"{binaries}{os.pathsep}{os.environ['PATH']}",
            "FAKE_GH_ANSWERS": json.dumps({"token": token, **(answers or {})}),
            "GH_TOKEN": "",
        }
        payload = tool_use("Bash", {"command": command}, cwd=str(project))
        return run_hook(HOOK, payload, env=env)

    return _run


def _assert_asks(result: HookResult, text: str) -> None:
    assert result.code == 0, result.stderr
    decision = json.loads(result.stdout)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "ask"
    assert text in decision["permissionDecisionReason"]


def _run_answer(path: str, run_id: int = 7) -> dict[str, object]:
    return {"id": run_id, "path": path, "head_branch": "main", "workflow_id": 3}


def _newest(run_id: int) -> dict[str, object]:
    return {"workflow_runs": [{"id": run_id}]}


@pytest.mark.parametrize(
    "command",
    [
        f"{AS_OWNER}gh variable set BOARD_SIGNED_OTA_ENABLED --body true --repo acme/board",
        f"{AS_OWNER}gh secret set APP_SIGNING_KEY_B64 --repo acme/board",
        f"{AS_OWNER}gh secret delete FTP_PASSWORD",
        f"{AS_OWNER}gh secret set BOARD_UNLOCK",
        f"{AS_OWNER}gh variable set --repo acme/board BOARD_MODE",
        f"{AS_OWNER}gh api -X PUT repos/acme/board/actions/secrets/OTA_KEY",
        f"{AS_OWNER}gh api -X PATCH repos/acme/board/actions/variables/BOARD_MODE",
        f"{AS_OWNER}gh api repos/acme/board/environments/prod/variables/OTA_ROOT -X DELETE",
        f"{AS_OWNER}gh secret set -f secrets.env",
    ],
)
def test_a_release_variable_or_secret_is_denied(guard, command):
    # Arrange
    request = command

    # Act
    result = guard(request)

    # Assert
    assert_blocked(result, "variable or secret")


@pytest.mark.parametrize(
    "command",
    [
        f"{AS_OWNER}gh secret set COVERAGE_UPLOAD",
        f"{AS_OWNER}gh variable set COLOR --body blue",
        f"{AS_OWNER}gh variable list",
        f"{AS_OWNER}gh api repos/acme/board/actions/variables/OTA_ROOT",
        f"{AS_OWNER}gh variable",
        f"{AS_OWNER}gh",
        f"{AS_OWNER}gh api",
        f"{AS_OWNER}gh run list",
        f"{AS_OWNER}gh api -X POST repos/acme/board/issues",
        "make test",
        "git status",
        "git push origin main",
        "git push",
        "git push origin --delete old",
        "gh workflow run check.yml",
        "gh workflow list",
        "gh release list",
        "git commit -m 'gh secret set OTA_KEY'",
        "",
    ],
)
def test_an_ordinary_command_runs(guard, command):
    # Arrange
    request = command

    # Act
    result = guard(request)

    # Assert
    assert_allowed(result)
    assert result.stdout == ""


@pytest.mark.parametrize(
    "command",
    [
        "git tag v9.9.9 && git push origin v9.9.9",
        "git push origin refs/tags/v1.0.0",
        "git push origin HEAD:refs/tags/v1.0.0",
        "git push --tags",
        "git push --follow-tags origin main",
        "git push --mirror",
        "git push origin tag 1.2.3",
        "git push origin :v1.0.0",
        "git push origin nightly",
        f"{AS_OWNER}gh release create v1.0.0",
        f"{AS_OWNER}gh release delete v1.0.0",
        f"{AS_OWNER}gh api repos/acme/board/git/refs -f ref=refs/tags/v1 -X POST",
    ],
)
def test_a_release_tag_is_denied_where_the_project_forbids_it(guard, project, command):
    # Arrange
    identity = ("-c", "user.name=a", "-c", "user.email=a@b.c")
    _git(project, *identity, "commit", "-q", "--allow-empty", "-m", "x")
    _git(project, "tag", "nightly")

    # Act
    result = guard(command)

    # Assert
    assert_blocked(result, "AGENTS.md")


@pytest.mark.parametrize(
    "text", ["# Rules\n\nNever nest HTML tags in output.\n", "Push release tags often."]
)
def test_a_release_tag_is_pushed_where_the_project_allows_it(guard, project, text):
    # Arrange
    (project / "AGENTS.md").write_text(text, encoding="utf-8")

    # Act
    result = guard("git push origin v1.0.0")

    # Assert
    assert_allowed(result)


def test_a_tag_push_is_denied_when_the_policy_cannot_be_read(guard, project):
    # Arrange
    (project / "AGENTS.md").chmod(0)

    # Act
    result = guard("git push origin v1.0.0")

    # Assert
    assert_blocked(result, "could not be checked")


def test_a_tag_push_from_another_directory_reads_that_project(guard, tmp_path):
    # Arrange
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q")

    # Act
    result = guard(f"git -C {other} push origin v1.0.0")

    # Assert
    assert_allowed(result)


def test_a_tag_push_outside_a_repository_runs(tool_use, run_hook, tmp_path):
    # Arrange
    payload = tool_use("Bash", {"command": "git push origin v1.0.0"}, cwd=str(tmp_path))

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


@pytest.mark.parametrize(
    "command",
    [
        "gh workflow run release.yml",
        f"{AS_OWNER}gh workflow run release --ref main",
        "gh workflow run unknown.yml",
        "gh workflow run 'Some display name'",
        "gh workflow run",
        "gh api -X POST repos/acme/board/actions/workflows/release.yml/dispatches",
        "gh api repos/acme/board/dispatches -f event_type=ship",
    ],
)
def test_a_release_dispatch_asks_first(guard, command):
    # Arrange
    request = command

    # Act
    result = guard(request)

    # Assert
    _assert_asks(result, "workflow")


@pytest.mark.parametrize(
    "command",
    [
        f"{AS_OWNER}gh run rerun 7 --failed",
        f"{AS_OWNER}gh run rerun --repo acme/board 7",
        f"{AS_OWNER}gh api -X POST repos/acme/board/actions/runs/7/rerun",
        f"{AS_OWNER}gh api -X POST repos/acme/board/actions/runs/7/rerun-failed-jobs",
    ],
)
def test_an_older_release_run_is_denied(guard, command):
    # Arrange
    answers = {"run": _run_answer(".github/workflows/release.yml"), "runs": _newest(9)}

    # Act
    result = guard(command, answers)

    # Assert
    assert_blocked(result, "run 9 is newer")


def test_the_newest_release_run_asks_first(guard):
    # Arrange
    answers = {
        "run": _run_answer(".github/workflows/release.yml@main"),
        "runs": _newest(7),
    }

    # Act
    result = guard(f"{AS_OWNER}gh run rerun 7", answers)

    # Assert
    _assert_asks(result, "newest")


def test_a_run_of_another_repository_is_judged_by_its_own_workflow(guard):
    # Arrange
    answers = {
        "run": _run_answer(".github/workflows/ci.yml@main"),
        "contents": CHECK_WORKFLOW,
    }

    # Act
    result = guard(f"{AS_OWNER}gh run rerun 7 -R acme/other --failed", answers)

    # Assert
    assert_allowed(result)


@pytest.mark.parametrize("contents", [{"contents": RELEASE_WORKFLOW}, {}])
def test_another_repository_that_may_publish_still_asks(guard, contents):
    # Arrange
    run = _run_answer(".github/workflows/ci.yml")
    answers = {"run": run, "runs": _newest(7), **contents}

    # Act
    result = guard(f"{AS_OWNER}gh run rerun 7 -R acme/other", answers)

    # Assert
    _assert_asks(result, "newest")


def test_a_run_that_publishes_nothing_is_rerun_freely(guard):
    # Arrange
    answers = {"run": _run_answer(".github/workflows/check.yml")}

    # Act
    result = guard(f"{AS_OWNER}gh run rerun 7", answers)

    # Assert
    assert_allowed(result)


@pytest.mark.parametrize(
    ("command", "answers"),
    [
        (f"{AS_OWNER}gh run rerun 7", {}),
        (f"{AS_OWNER}gh run rerun 7", {"run": "not json"}),
        (f"{AS_OWNER}gh run rerun 7", {"run": [1]}),
        (f"{AS_OWNER}gh run rerun 7", {"run": _run_answer("x.yml")}),
        (f"{AS_OWNER}gh run rerun 7", {"run": _run_answer("x.yml"), "runs": {}}),
        (f"{AS_OWNER}gh run rerun 7", {"token_exit": 1}),
        ("gh run rerun 7", {}),
        (f"{AS_OWNER}gh run rerun", {}),
    ],
)
def test_a_rerun_that_cannot_be_checked_is_denied(guard, command, answers):
    # Arrange
    request = command

    # Act
    result = guard(request, answers)

    # Assert
    assert_blocked(result, "could not be checked")


def test_a_rerun_outside_a_github_checkout_is_denied(guard, project):
    # Arrange
    _git(project, "remote", "remove", "origin")

    # Act
    result = guard(f"{AS_OWNER}gh run rerun 7")

    # Assert
    assert_blocked(result, "could not be checked")


def test_the_operator_variable_switches_the_guard_off(tool_use, run_hook, project):
    # Arrange
    payload = tool_use("Bash", {"command": "git push origin v1.0.0"}, cwd=str(project))

    # Act
    result = run_hook(HOOK, payload, env={"RELEASE_SURFACE_GUARD_DISABLE": "1"})

    # Assert
    assert_allowed(result)


def test_another_tool_is_ignored(tool_use, run_hook):
    # Arrange
    payload = tool_use("Read", {"command": "gh secret set OTA_KEY"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)
