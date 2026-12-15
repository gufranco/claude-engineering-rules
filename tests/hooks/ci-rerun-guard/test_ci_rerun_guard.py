from __future__ import annotations

import pytest
from faker import Faker

from _helpers.hook_assertions import assert_allowed, assert_blocked

HOOK = "ci-rerun-guard"
FAKER_SEED = 20261215


def _run_id() -> str:
    generator = Faker()
    generator.seed_instance(FAKER_SEED)
    return generator.numerify("4##########")


RUN = _run_id()

BLOCKED = [
    f"gh run rerun {RUN} --failed -R octocat/project",
    f"GH_TOKEN=$(gh auth token --user octocat) gh run rerun {RUN}",
    f"gh api -X POST repos/octocat/project/actions/runs/{RUN}/rerun-failed-jobs",
    f"gh api --method POST repos/octocat/project/actions/runs/{RUN}/rerun",
    f"glab ci retry {RUN}",
    f"CI_RERUN_REASON='timing flake on a loaded runner' gh run rerun {RUN} --failed",
    f"CI_RERUN_REASON='runner was slow, intermittent test' gh run rerun {RUN} --failed",
    f"for r in {RUN}; do gh run rerun $r --failed; done",
]


@pytest.mark.parametrize("command", BLOCKED)
def test_blocks_a_rerun_without_a_named_runner_cause(command, tool_use, run_hook):
    # Arrange
    payload = tool_use("Bash", {"command": command})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_blocked(result, "A rerun hides the failure")
    assert ("BLOCKED by ci-rerun-guard" in stderr, "--log-failed" in stderr) == (
        True,
        True,
    )


ALLOWED = [
    f"CI_RERUN_REASON='runner lost communication with the server' gh run rerun {RUN} --failed",
    f'CI_RERUN_REASON="job cancelled by a superseding push" gh run rerun {RUN}',
    f"CI_RERUN_REASON=registry-outage glab ci retry {RUN}",
    f"gh run view {RUN} --log-failed",
    "gh run rerun --help",
    "echo 'never run gh run rerun on a flake'",
    f"gh api repos/octocat/project/actions/runs/{RUN}",
]


@pytest.mark.parametrize("command", ALLOWED)
def test_allows_runner_causes_reads_and_mentions(command, tool_use, run_hook):
    # Arrange
    payload = tool_use("Bash", {"command": command})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_disable_variable_lets_the_rerun_through(tool_use, run_hook):
    # Arrange
    payload = tool_use("Bash", {"command": f"gh run rerun {RUN} --failed"})

    # Act
    result = run_hook(HOOK, payload, env={"CI_RERUN_DISABLE": "1"})

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_profile_disable_short_circuits(tool_use, run_hook):
    # Arrange
    payload = tool_use("Bash", {"command": f"gh run rerun {RUN} --failed"})

    # Act
    result = run_hook(HOOK, payload, env={"CLAUDE_DISABLED_HOOKS": HOOK})

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""


def test_ignores_tools_other_than_bash(tool_use, run_hook):
    # Arrange
    payload = tool_use(
        "Write", {"file_path": "/repo/notes.md", "content": f"gh run rerun {RUN}"}
    )

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_allowed(result)
    assert stderr == ""
