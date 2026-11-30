#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _lib.audit_log import record as _audit  # noqa: E402
from _lib.hardware_actions import (  # noqa: E402
    HardwareAction,
    ScriptUnreadableError,
    hardware_actions,
    severity,
)
from _lib.hardware_evidence import EvidenceError, artifacts, device  # noqa: E402
from _lib.hardware_profile import HardwareProfileError  # noqa: E402
from _lib.hardware_tools import ActionKind  # noqa: E402
from _lib.hook_input import read_hook_payload, tool_input_of  # noqa: E402
from _lib.hook_profile import should_run  # noqa: E402

HOOK_NAME = "hardware-action-guard"
ENV_DISABLE: Final = "HARDWARE_ACTION_GUARD_DISABLE"
RULE: Final = "standards/bench-evidence.md"

FORBIDDEN: Final = (
    "BLOCKED by {hook}: a fuse write or a full flash erase is never run by the agent. "
    "It cannot be undone, or it removes the only image the board boots.\n"
    "Give the user this line and what it destroys, then wait for the result:\n"
    "! {command}\n"
)
UNPROVEN: Final = (
    "BLOCKED by {hook}: a command that reaches hardware could not be checked, so it "
    "was not run: {detail}.\n"
    "A write needs a readable artifact, a readable script and a valid hardware profile. "
    "Name the artifact in the command, or describe the script in the machine-local "
    "hardware-profile.json, starting from hardware-profile.example.json.\n"
    "Rule: {rule}\n"
)
ASK: Final = (
    "This command reaches physical hardware.\n"
    "{body}\n"
    "Approve only this step, and only with the board in the state it needs. A failed "
    "attempt, a reset, a retry or another artifact needs a new approval.\n"
    "Rule: {rule}"
)


def _describe(action: HardwareAction) -> str:
    lines = [f"action: {action.tool}, {action.kind.value}", f"device: {device(action)}"]
    named = [
        f"artifact: {item.path}, {item.size} bytes, SHA-256 {item.sha256}"
        for item in artifacts(action)
    ]
    return "\n".join([*lines, *(named or ["artifact: none named"])])


def _block(message: str, command: str, reason: str) -> int:
    sys.stderr.write(message)
    _audit(
        hook=HOOK_NAME,
        decision="block",
        tool="Bash",
        reason=reason,
        command_excerpt=command[:240],
    )
    return 2


def _ask(actions: tuple[HardwareAction, ...], command: str) -> int:
    body = "\n\n".join(_describe(action) for action in actions)
    decision = {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": ASK.format(body=body, rule=RULE),
    }
    sys.stdout.write(json.dumps({"hookSpecificOutput": decision}))
    _audit(hook=HOOK_NAME, decision="ask", tool="Bash", command_excerpt=command[:240])
    return 0


def _decide(command: str, cwd: str) -> int:
    actions = hardware_actions(command, cwd)
    if not actions:
        return 0
    if max(actions, key=severity).kind is ActionKind.FORBIDDEN:
        message = FORBIDDEN.format(hook=HOOK_NAME, command=command)
        return _block(message, command, "fuse write or full flash erase")
    return _ask(actions, command)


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
    except (EvidenceError, HardwareProfileError, ScriptUnreadableError) as error:
        detail = f"{type(error).__name__}: {error}"
        message = UNPROVEN.format(hook=HOOK_NAME, detail=detail, rule=RULE)
        return _block(message, command, detail)


if __name__ == "__main__":
    raise SystemExit(main())
