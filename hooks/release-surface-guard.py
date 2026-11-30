#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _lib.audit_log import record as _audit  # noqa: E402
from _lib.hook_input import read_hook_payload, tool_input_of  # noqa: E402
from _lib.hook_profile import should_run  # noqa: E402
from _lib.release_runs import run_order  # noqa: E402
from _lib.release_surface import (  # noqa: E402
    SurfaceAction,
    SurfaceError,
    SurfaceKind,
    forbidding_policy,
    surface_actions,
)

HOOK_NAME = "release-surface-guard"
ENV_DISABLE: Final = "RELEASE_SURFACE_GUARD_DISABLE"

CONFIG: Final = (
    "{detail} is a variable or secret the release path reads. Changing it can turn on "
    "signing enforcement or publication for devices already in use, and some of those "
    "switches cannot be turned back. The agent never sets it."
)
TAG: Final = (
    "{detail} writes a release tag, and {policy} forbids that here: the release "
    "workflow allocates every tag."
)
DISPATCH: Final = (
    "This dispatches the workflow {detail}, which publishes, signs or deploys, or could "
    "not be read here. Approve only this dispatch."
)
OLDER: Final = (
    "run {requested} is not the newest of its release workflow: run {newest} is newer. "
    "Rerunning an older release can move a published channel back to it."
)
NEWEST: Final = (
    "run {requested} is the newest run of a release workflow. Rerunning it publishes "
    "again. Approve only this rerun."
)
BLOCKED: Final = (
    "BLOCKED by {hook}: {reason}\n"
    "Tell the user what the command changes and give them this line:\n"
    "! {command}\n"
)


@dataclass(frozen=True, slots=True)
class Verdict:
    blocks: bool
    reason: str


def _tag_verdict(action: SurfaceAction) -> Verdict | None:
    policy = forbidding_policy(action.cwd)
    if not policy:
        return None
    return Verdict(True, TAG.format(detail=action.detail, policy=policy))


def _rerun_verdict(action: SurfaceAction, command: str) -> Verdict | None:
    order = run_order(action, command)
    if not order.publishes:
        return None
    blocks = order.newest != order.requested
    template = OLDER if blocks else NEWEST
    reason = template.format(requested=order.requested, newest=order.newest)
    return Verdict(blocks, reason)


def _verdict(action: SurfaceAction, command: str) -> Verdict | None:
    if action.kind is SurfaceKind.CONFIG:
        return Verdict(True, CONFIG.format(detail=action.detail))
    if action.kind is SurfaceKind.TAG:
        return _tag_verdict(action)
    if action.kind is SurfaceKind.RERUN:
        return _rerun_verdict(action, command)
    return Verdict(False, DISPATCH.format(detail=action.detail))


def _block(reason: str, command: str) -> int:
    sys.stderr.write(BLOCKED.format(hook=HOOK_NAME, reason=reason, command=command))
    _audit(
        hook=HOOK_NAME,
        decision="block",
        tool="Bash",
        reason=reason[:120],
        command_excerpt=command[:240],
    )
    return 2


def _ask(reason: str, command: str) -> int:
    decision = {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": reason,
    }
    sys.stdout.write(json.dumps({"hookSpecificOutput": decision}))
    _audit(hook=HOOK_NAME, decision="ask", tool="Bash", command_excerpt=command[:240])
    return 0


def _decide(command: str, cwd: str) -> int:
    found = (_verdict(action, command) for action in surface_actions(command, cwd))
    verdicts = [verdict for verdict in found if verdict is not None]
    blocking = [verdict.reason for verdict in verdicts if verdict.blocks]
    if blocking:
        return _block("\n".join(blocking), command)
    if verdicts:
        return _ask("\n".join(verdict.reason for verdict in verdicts), command)
    return 0


def main() -> int:
    if os.environ.get(ENV_DISABLE) == "1" or not should_run(HOOK_NAME):
        return 0
    payload = read_hook_payload(HOOK_NAME)
    if payload.get("tool_name") != "Bash":
        return 0
    command = str(tool_input_of(payload).get("command") or "")
    cwd = str(payload.get("cwd") or os.getcwd())
    try:
        return _decide(command, cwd)
    except SurfaceError as error:
        return _block(
            f"a release-affecting command could not be checked: {error}", command
        )


if __name__ == "__main__":
    raise SystemExit(main())
