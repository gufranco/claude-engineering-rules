#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Mapping

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _lib.audit_log import record as _audit  # noqa: E402
from _lib.bypass import is_bypassed  # noqa: E402
from _lib.hook_input import read_hook_payload, tool_input_of  # noqa: E402
from _lib.hook_profile import should_run  # noqa: E402
from _lib.outgoing_commits import MAX_OUTGOING_COMMITS, PushInvocation, find_pushes  # noqa: E402
from _lib.output import block  # noqa: E402
from _lib.isolation_detectors import is_test_source  # noqa: E402
from _lib.isolation_proof import (  # noqa: E402
    RECORD_NAME,
    content_hash,
    missing_proofs,
    needs_proof,
)

HOOK = "test-isolation-push-gate"
ENV_DISABLE = "TEST_ISOLATION_PROOF_DISABLE"
GIT_TIMEOUT_S = 30
PROOF_TOOL = "~/.claude/tools/test-isolation-proof.py"

WHY = (
    "A test that passes once on the author's machine can still depend on order, on\n"
    "rows other tests leave, on its neighbours or on runner speed. The proof runs\n"
    "each changed test alone, shuffled, twice on one database, beside its\n"
    "neighbours, in parallel and under CPU contention, and records the exact\n"
    "content it passed on."
)


def _git(directory: str, *args: str) -> subprocess.CompletedProcess[bytes] | None:
    try:
        done = subprocess.run(
            ["git", "-C", directory, *args],
            capture_output=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done if done.returncode == 0 else None


def _changed_tests(push: PushInvocation) -> tuple[str, ...] | None:
    done = _git(
        push.directory,
        "log",
        f"--max-count={MAX_OUTGOING_COMMITS}",
        "--format=",
        "--name-only",
        *push.sources,
        "--not",
        "--remotes",
        "--",
    )
    if done is None:
        return None
    names = {
        line.strip() for line in done.stdout.decode("utf-8", "replace").splitlines()
    }
    return tuple(sorted(name for name in names if name and is_test_source(name)))


def _digests(push: PushInvocation, names: tuple[str, ...]) -> dict[str, str]:
    shown = {
        name: _git(push.directory, "show", f"{push.sources[0]}:{name}")
        for name in names
    }
    return {
        name: content_hash(done.stdout)
        for name, done in shown.items()
        if done is not None and needs_proof(name, done.stdout)
    }


def _record(directory: str) -> Mapping[str, object]:
    located = _git(directory, "rev-parse", "--git-path", RECORD_NAME)
    path = os.path.join(directory, located.stdout.decode().strip()) if located else ""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def findings(push: PushInvocation) -> list[str]:
    if not push.sources:
        return []
    names = _changed_tests(push)
    if names is None:
        return [
            f"could not read the outgoing commits in {push.directory}; the push stays blocked until they can be checked"
        ]
    missing = missing_proofs(_record(push.directory), _digests(push, names))
    return [f"{push.directory}: {name}" for name in missing]


def _message(found: list[str]) -> str:
    return block(
        hook=HOOK,
        rule_anchor="standards/testing.md#deterministic-tests",
        detected="Changed test files with no proof for their current content:\n"
        + "\n".join(f"  {line}" for line in found),
        why=WHY,
        fix=(
            f"  Run the proof from the folder the runner starts in, then push again:\n"
            f"  python3 {PROOF_TOOL} --cwd <package dir> [--command '<runner command>'] <test files>\n"
            "  Fix every mode it reports as FAIL; a failing mode is a test defect.\n"
            "  Any runner works: pass --runner other --command '<runner command>' when it is not detected.\n"
            "  On a busy machine, --budget <seconds> bounds the run; modes it does not reach are recorded as not run.\n"
            "  Then push again yourself. This block covers this push only: never hand it or a later push to the user."
        ),
        bypass_when="The owner accepted pushing these tests without the proof.",
        decision="FIX-AND-RETRY",
        env_var=ENV_DISABLE,
        safety="a test that depends on order, leftover rows or runner speed ships.",
    )


def main() -> int:
    if not should_run(HOOK) or os.environ.get(ENV_DISABLE) == "1" or is_bypassed(HOOK):
        return 0
    data = read_hook_payload(HOOK)
    command = tool_input_of(data).get("command", "")
    if data.get("tool_name") != "Bash" or not isinstance(command, str):
        return 0
    cwd = data.get("cwd")
    pushes = find_pushes(command, cwd if isinstance(cwd, str) and cwd else os.getcwd())
    found = [line for push in pushes for line in findings(push)]
    if not found:
        return 0
    sys.stderr.write(_message(found))
    _audit(
        hook=HOOK,
        decision="block",
        tool="Bash",
        reason="unproven tests",
        command_excerpt=command[:200],
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
