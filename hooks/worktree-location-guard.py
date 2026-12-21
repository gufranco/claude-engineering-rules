#!/usr/bin/env python3
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _lib.audit_log import record as _audit  # noqa: E402
from _lib.bypass import is_bypassed  # noqa: E402
from _lib.hook_input import read_hook_payload, tool_input_of  # noqa: E402
from _lib.hook_profile import should_run  # noqa: E402
from _lib.output import block  # noqa: E402
from _lib.shell_expansion import SUBSTITUTED, SimpleCommand, expanded_commands  # noqa: E402
from _lib.shell_segments import command_head  # noqa: E402
from _lib.worktree_location import is_sibling, main_root, sibling_path  # noqa: E402

HOOK: Final = "worktree-location-guard"
BYPASS_ENV: Final = "WORKTREE_LOCATION_DISABLE"
RULE_ANCHOR: Final = "rules/disk-hygiene.md"
GLOBAL_OPTIONS_WITH_VALUE: Final = frozenset(
    {
        "-C",
        "-c",
        "--git-dir",
        "--work-tree",
        "--namespace",
        "--config-env",
        "--attr-source",
    }
)
ADD_OPTIONS_WITH_VALUE: Final = frozenset({"-b", "-B", "--reason"})
PATH_OPERAND: Final = {"add": 0, "move": 1}
WHY: Final = (
    "Worktrees scattered through .claude/worktrees, .work, ~/.cache and temp folders "
    "are forgotten, fill the disk, and leave prunable metadata behind when their "
    "folder is deleted. One layout, beside the repository, keeps every worktree in "
    "sight of git worktree list and of the person who owns the disk."
)
BYPASS_WHEN: Final = "The owner asked for this exact worktree path."


@dataclass(frozen=True, slots=True)
class Placement:
    target: str
    cwd: str


def _after_global_options(words: list[str], cwd: str) -> tuple[list[str], str]:
    index, here = 1, cwd
    while index < len(words) and words[index].startswith("-"):
        if words[index] == "-C" and index + 1 < len(words):
            here = os.path.join(here, words[index + 1])
        index += 2 if words[index] in GLOBAL_OPTIONS_WITH_VALUE else 1
    return words[index:], here


def _operands(args: list[str]) -> list[str]:
    operands: list[str] = []
    skip = False
    for arg in args:
        if skip or arg in ADD_OPTIONS_WITH_VALUE:
            skip = not skip
            continue
        if not arg.startswith("-"):
            operands = [*operands, arg]
    return operands


def _placement(command: SimpleCommand) -> Placement | None:
    name, words = command_head(list(command.words))
    if name != "git":
        return None
    rest, here = _after_global_options(words, command.cwd)
    if rest[:1] != ["worktree"] or len(rest) < 2 or rest[1] not in PATH_OPERAND:
        return None
    operands = _operands(rest[2:])
    index = PATH_OPERAND[rest[1]]
    return Placement(operands[index], here) if len(operands) > index else None


def _fix(target: str, root: Path | None) -> str:
    name = Path(target).name or "<name>"
    sibling = sibling_path(root, name) if root else Path("<repo>/../<repo>-<name>")
    return (
        "Put the worktree beside the main repository, named <repo>-<name>:\n"
        f'  git worktree add -b <new-branch> "{sibling}" origin/<base-branch>\n'
        "Use a literal path, so the location can be checked before the command runs.\n"
        "Remove it with git worktree remove when the work is merged or dropped."
    )


def _problem(placement: Placement) -> tuple[str, Path | None] | None:
    if "$" in placement.target or SUBSTITUTED in placement.target:
        return f"{placement.target} is not a literal path", None
    root = main_root(placement.cwd)
    if root is None:
        return f"no repository found from {placement.cwd}", None
    target = Path(os.path.normpath(os.path.join(placement.cwd, placement.target)))
    if is_sibling(target, root):
        return None
    return f"{target} is not beside {root}", root


def _command(payload: dict[str, object]) -> str:
    command = tool_input_of(payload).get("command")
    is_bash = payload.get("tool_name") == "Bash"
    return command if is_bash and isinstance(command, str) else ""


def _first_problem(payload: dict[str, object]) -> tuple[str, str, Path | None] | None:
    cwd = str(payload.get("cwd") or os.getcwd())
    for command in expanded_commands(_command(payload), cwd):
        placement = _placement(command)
        if placement is None:
            continue
        found = _problem(placement)
        if found is not None:
            return placement.target, *found
    return None


def main() -> int:
    if not should_run(HOOK) or os.environ.get(BYPASS_ENV) == "1" or is_bypassed(HOOK):
        return 0
    problem = _first_problem(read_hook_payload(HOOK))
    if problem is None:
        return 0
    target, detected, root = problem
    print(
        block(
            hook=HOOK,
            rule_anchor=RULE_ANCHOR,
            detected=f"A worktree would be placed outside the sibling layout: {detected}",
            why=WHY,
            fix=_fix(target, root),
            bypass_when=BYPASS_WHEN,
            decision="FIX-AND-RETRY",
            env_var=BYPASS_ENV,
        ),
        file=sys.stderr,
    )
    _audit(hook=HOOK, decision="block", reason="worktree outside the sibling layout")
    return 2


if __name__ == "__main__":
    sys.exit(main())
