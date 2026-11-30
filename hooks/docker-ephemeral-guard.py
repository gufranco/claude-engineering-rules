#!/usr/bin/env python3
from __future__ import annotations

import os
import shlex
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _lib.audit_log import record as _audit_record  # noqa: E402
from _lib.bypass import is_bypassed  # noqa: E402
from _lib.hook_input import read_hook_payload, tool_input_of  # noqa: E402
from _lib.hook_profile import should_run  # noqa: E402
from _lib.output import block as _block  # noqa: E402
from _lib.shell_segments import (  # noqa: E402
    command_head,
    operator_segments,
    strip_heredoc_bodies,
)

HOOK_NAME: Final[str] = "docker-ephemeral-guard"
ENV_DISABLE: Final[str] = "DOCKER_EPHEMERAL_GUARD_DISABLE"
DOCKER_HEADS: Final[frozenset[str]] = frozenset({"docker", "docker-compose"})
GROUPS: Final[frozenset[str]] = frozenset(
    {"container", "image", "buildx", "builder", "compose"}
)
VALUE_FLAGS: Final[frozenset[str]] = frozenset(
    {
        "-c",
        "-f",
        "-H",
        "-p",
        "--ansi",
        "--config",
        "--context",
        "--env-file",
        "--file",
        "--host",
        "--log-level",
        "--parallel",
        "--profile",
        "--progress",
        "--project-directory",
        "--project-name",
    }
)
HELP_FLAGS: Final[frozenset[str]] = frozenset({"--help"})
RM_FLAGS: Final[frozenset[str]] = frozenset({"--rm", "--rm=true"})
NO_CACHE_FLAGS: Final[frozenset[str]] = frozenset({"--no-cache", "--no-cache=true"})
RUN_VERBS: Final[frozenset[str]] = frozenset({"run", "create"})


def _docker_invocations(command: str) -> Iterator[list[str]]:
    for segment, _ in operator_segments(strip_heredoc_bodies(command)):
        try:
            tokens = shlex.split(segment)
        except ValueError:
            continue
        head, rest = command_head(tokens)
        if head == "sudo":
            head, rest = command_head(rest[1:])
        if head in DOCKER_HEADS:
            yield rest


def _words(tokens: list[str]) -> list[str]:
    words: list[str] = []
    skip = False
    for token in tokens[1:]:
        if skip or token.startswith("-"):
            skip = not skip and token in VALUE_FLAGS
            continue
        words = [*words, token]
    return words


def _verb(tokens: list[str]) -> tuple[bool, str]:
    words = [*_words(tokens), "", ""]
    if os.path.basename(tokens[0]) == "docker-compose":
        return True, words[0]
    if words[0] in GROUPS:
        return words[0] == "compose", words[1]
    return False, words[0]


def missing_flag(command: str) -> str | None:
    for tokens in _docker_invocations(command):
        flags = frozenset(tokens)
        compose, verb = _verb(tokens)
        if flags & HELP_FLAGS:
            continue
        if (
            verb in RUN_VERBS
            and not (compose and verb == "create")
            and not flags & RM_FLAGS
        ):
            return "--rm"
        if verb == "build" and not flags & NO_CACHE_FLAGS:
            return "--no-cache"
    return None


def _message(flag: str) -> str:
    action = "a container started" if flag == "--rm" else "an image build"
    return _block(
        hook=HOOK_NAME,
        rule_anchor="rules/docker-dependencies.md",
        detected=f"Docker: {action} without {flag}.",
        why=(
            "Docker state on this machine is ephemeral. A container is removed when it "
            "exits, and a build never reuses or keeps layer cache."
        ),
        fix=f"Add {flag} to the command, or to the Makefile or script target it calls.",
        bypass_when="The command is a one-off inspection that must keep the container.",
        decision="FIX-AND-RETRY",
        env_var=ENV_DISABLE,
    )


def main() -> int:
    if os.environ.get(ENV_DISABLE) == "1" or is_bypassed(HOOK_NAME):
        return 0
    if not should_run(HOOK_NAME):
        return 0
    payload = read_hook_payload(HOOK_NAME)
    if payload.get("tool_name") != "Bash":
        return 0
    command = str(tool_input_of(payload).get("command") or "")
    flag = missing_flag(command)
    if flag is None:
        return 0
    sys.stderr.write(_message(flag))
    _audit_record(
        hook=HOOK_NAME,
        decision="block",
        decision_class="block",
        reason=f"docker command without {flag}",
        tool="Bash",
        command_excerpt=command[:200],
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
