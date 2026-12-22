#!/usr/bin/env python3
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib.hook_input import read_hook_payload, tool_input_of  # noqa: E402

from _lib.audit_log import record as _audit_record  # noqa: E402
from _lib.bypass import is_bypassed  # noqa: E402
from _lib.commit_scope import add_scope, commits_all, repo_dir, within  # noqa: E402
from _lib.git_invocation import strip_git_global_options  # noqa: E402
from _lib.output import block as _block  # noqa: E402

HOOK_NAME = "staged-scope-guard"
ENV_DISABLE = "STAGED_SCOPE_GUARD_DISABLE"
GIT_TIMEOUT_SECONDS = 5
COMMIT_PATTERN = re.compile(r"\bgit\s+commit\b")


def _read_command() -> tuple[str, str]:
    data = read_hook_payload(HOOK_NAME)
    command = str(tool_input_of(data).get("command") or "")
    cwd = data.get("cwd")
    return command, cwd if isinstance(cwd, str) else ""


def _git(repo: str, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", repo, *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    return result.stdout if result.returncode == 0 else None


def _strays(command: str, cwd: str) -> list[str]:
    whole, paths = add_scope(command)
    if whole or not paths or commits_all(command):
        return []
    repo = repo_dir(command, cwd)
    prefix = _git(repo, "rev-parse", "--show-prefix")
    staged = _git(repo, "diff", "--cached", "--name-only", "-z")
    if prefix is None or staged is None:
        return []
    named = [os.path.normpath(prefix.strip() + path) for path in paths]
    return sorted(
        name for name in staged.split("\0") if name and not within(name, named)
    )


def _audit(command: str) -> None:
    _audit_record(
        hook=HOOK_NAME,
        decision="block",
        decision_class="block",
        reason="commit would include paths staged before this command",
        tool="Bash",
        command_excerpt=command[:200],
    )


def _block_message(strays: list[str]) -> str:
    detected = "\n".join(
        [f"{len(strays)} path(s) are staged but not named in this command's git add:"]
        + [f"  {name}" for name in strays]
    )
    return _block(
        hook=HOOK_NAME,
        rule_anchor="standards/git-workflow.md",
        detected=detected,
        why=(
            "git commit records the whole index, so a file staged by an earlier "
            "call, a validation run or a rejected commit lands in this commit under "
            "a message that does not describe it."
        ),
        fix=(
            "Unstage what belongs elsewhere, or name it in the git add:\n"
            + "\n".join(f"  git restore --staged {name}" for name in strays)
        ),
        bypass_when=(
            "Every listed path belongs in this commit and naming each one is "
            "impractical. Prefer adding the paths to the git add."
        ),
        decision="STOP-AND-ASK",
        env_var=ENV_DISABLE,
        safety="later commits in the same session will not be checked.",
    )


def main() -> int:
    if os.environ.get(ENV_DISABLE) == "1" or is_bypassed(HOOK_NAME):
        return 0
    command, cwd = _read_command()
    if not COMMIT_PATTERN.search(strip_git_global_options(command)):
        return 0
    strays = _strays(command, cwd)
    if not strays:
        return 0
    sys.stderr.write(_block_message(strays))
    _audit(command)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
