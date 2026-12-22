from __future__ import annotations

import os
import re
import shlex
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass

from _lib.dangerous_command_push import git_push_directory
from _lib.shell_segments import command_head, unquoted_segments
from _lib.shell_variables import expand, known_variables, with_variables

GIT_TIMEOUT_SECONDS = 10
CURRENT_BRANCH = re.compile(
    r"\$\(git (?:branch --show-current|rev-parse --abbrev-ref HEAD|symbolic-ref --short HEAD)\)"
)
MAX_OUTGOING_COMMITS = 1000


@dataclass(frozen=True, slots=True)
class PushInvocation:
    directory: str
    sources: tuple[str, ...]


REDIRECTION = re.compile(r"^\d*(?:<|>|&>)")
BARE_REDIRECTION = re.compile(r"^\d*(?:<|>>?|&>>?)$")


def _without_redirections(push_args: list[str]) -> list[str]:
    targets = {
        index + 1 for index, arg in enumerate(push_args) if BARE_REDIRECTION.match(arg)
    }
    return [
        arg
        for index, arg in enumerate(push_args)
        if index not in targets and not REDIRECTION.match(arg)
    ]


DELETE_FLAGS = frozenset({"--delete", "-d"})
OPTIONS_TAKING_A_VALUE = frozenset(
    {
        "-o",
        "--push-option",
        "--repo",
        "--receive-pack",
        "--exec",
        "--recurse-submodules",
    }
)


def _only_deletes(words: list[str]) -> bool:
    return any(
        word in DELETE_FLAGS and previous not in OPTIONS_TAKING_A_VALUE
        for previous, word in zip(["", *words], words, strict=False)
    )


def _refspec_sources(push_args: list[str]) -> tuple[str, ...]:
    words = _without_redirections(push_args)
    if _only_deletes(words):
        return ()
    refspecs = [arg for arg in words if not arg.startswith("-")][1:]
    if not refspecs:
        return ("HEAD",)
    sources = (spec.lstrip("+").split(":", 1)[0] for spec in refspecs)
    return tuple(source for source in sources if source)


def _words(segment: str, known: Mapping[str, str]) -> list[str]:
    text = with_variables(segment.strip(), known).lstrip("( ")
    closed = text.removesuffix(")") if text.count(")") > text.count("(") else text
    try:
        return shlex.split(closed)
    except ValueError:
        return []


def _folder_after(words: list[str], folder: str) -> str:
    if len(words) < 2 or words[0] != "cd" or words[1].startswith("-"):
        return folder
    return os.path.join(folder, expand(words[1], {}))


def _push_of(words: list[str], cwd: str) -> PushInvocation | None:
    head, args = command_head(words)
    if head != "git":
        return None
    pushes, directory = git_push_directory(args, cwd)
    if not pushes or directory is None:
        return None
    push_args = args[args.index("push") + 1 :]
    return PushInvocation(directory, _refspec_sources(push_args))


def find_pushes(command: str, cwd: str) -> tuple[PushInvocation, ...]:
    readable = CURRENT_BRANCH.sub("HEAD", command)
    known = known_variables(readable)
    folder = cwd
    found: tuple[PushInvocation | None, ...] = ()
    for segment in unquoted_segments(readable):
        words = _words(segment, known)
        folder = _folder_after(words, folder)
        found = (*found, _push_of(words, folder))
    return tuple(push for push in found if push is not None)


def _log_arguments(push: PushInvocation) -> list[str]:
    return [
        "git",
        "-C",
        push.directory,
        "log",
        f"--max-count={MAX_OUTGOING_COMMITS}",
        "--format=%B",
        *push.sources,
        "--not",
        "--remotes",
        "--",
    ]


def outgoing_messages(push: PushInvocation) -> str | None:
    if not push.sources:
        return ""
    try:
        result = subprocess.run(
            _log_arguments(push),
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    return result.stdout if result.returncode == 0 else None
