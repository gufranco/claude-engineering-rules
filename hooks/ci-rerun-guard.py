#!/usr/bin/env python3
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _lib.audit_log import record as _audit  # noqa: E402
from _lib.bypass import is_bypassed  # noqa: E402
from _lib.cli_invocations import ASSIGNMENT, PREFIX_WORDS, asks_for_help, segments  # noqa: E402
from _lib.hook_input import read_hook_payload, tool_input_of  # noqa: E402
from _lib.hook_profile import should_run  # noqa: E402
from _lib.output import block  # noqa: E402

HOOK = "ci-rerun-guard"
ENV_DISABLE = "CI_RERUN_DISABLE"
SHELL_KEYWORDS = frozenset({"do", "then", "else", "{", "(", "!"})
UNQUOTE = str.maketrans("", "", "'\"")
RERUN_ENDPOINT = re.compile(r"/actions/runs/[^/\s]+/rerun")
REASON = re.compile(
    r"\bCI_RERUN_REASON=(?:'(?P<single>[^']*)'|\"(?P<double>[^\"]*)\"|(?P<bare>\S+))"
)
RUNNER_CAUSE = re.compile(
    r"runner|cancel|supersed|billing|spending|registry|outage|network|rate.?limit|quota|disk|"
    r"lost communication|incident|checkout",
    re.IGNORECASE,
)
TEST_CAUSE = re.compile(
    r"flak|timing|intermittent|slow|race|random|transient|passe?s? locally|test",
    re.IGNORECASE,
)

WHY = (
    "A rerun hides the failure instead of explaining it. A test that fails once and\n"
    "passes on a rerun is flaky, and the next run fails on someone else's change."
)
FIX = (
    "  1. Read the failure: `gh run view <run-id> --log-failed`.\n"
    "  2. A failing test is a defect: reproduce it under load, fix it in this change,\n"
    "     per ~/.claude/standards/testing.md, Deterministic Tests.\n"
    "  3. A runner problem, such as a lost runner, a cancellation, a registry outage\n"
    "     or the spending limit, may rerun with the cause named inline:\n"
    "     CI_RERUN_REASON='runner lost communication' gh run rerun <run-id> --failed"
)


def _words(part: str) -> list[str]:
    words = part.translate(UNQUOTE).split()
    while words and (
        words[0] in SHELL_KEYWORDS
        or words[0] in PREFIX_WORDS
        or ASSIGNMENT.fullmatch(words[0])
    ):
        words = words[1:]
    return words


def _is_rerun(words: list[str]) -> bool:
    head, args = (os.path.basename(words[0]), tuple(words[1:])) if words else ("", ())
    if asks_for_help(args):
        return False
    if head == "gh":
        return args[:2] == ("run", "rerun") or (
            args[:1] == ("api",) and any(RERUN_ENDPOINT.search(a) for a in args)
        )
    return head == "glab" and args[:2] == ("ci", "retry")


def reruns(command: str) -> bool:
    return any(_is_rerun(_words(part)) for part in segments(command))


def named_runner_cause(command: str) -> bool:
    match = REASON.search(command)
    if match is None:
        return False
    reason = next(group for group in match.groups() if group is not None)
    return bool(RUNNER_CAUSE.search(reason)) and not TEST_CAUSE.search(reason)


def _message(command: str) -> str:
    return block(
        hook=HOOK,
        rule_anchor="standards/testing.md#deterministic-tests",
        detected=f"A CI rerun without a named runner cause:\n  {command[:200]}",
        why=WHY,
        fix=FIX,
        bypass_when="The owner asked for this rerun.",
        decision="FIX-AND-RETRY",
        env_var=ENV_DISABLE,
        safety="a flaky test ships green and fails again later.",
    )


def main() -> int:
    if not should_run(HOOK) or os.environ.get(ENV_DISABLE) == "1" or is_bypassed(HOOK):
        return 0
    data = read_hook_payload(HOOK)
    command = tool_input_of(data).get("command", "")
    if data.get("tool_name") != "Bash" or not isinstance(command, str):
        return 0
    if not reruns(command) or named_runner_cause(command):
        return 0
    sys.stderr.write(_message(command))
    _audit(
        hook=HOOK,
        decision="block",
        tool="Bash",
        reason="ci rerun",
        command_excerpt=command[:200],
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
