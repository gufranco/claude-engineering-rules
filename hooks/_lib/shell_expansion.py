from __future__ import annotations

import os
import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from _lib.shell_segments import (
    CODE_INTERPRETERS,
    DATA_SINKS,
    HEREDOC_START,
    command_head,
    line_segments,
    operator_segments,
    strip_heredoc_bodies,
)
from _lib.shell_variables import assignments, expand

MAX_DEPTH: Final = 4
SHELLS: Final = frozenset({"bash", "sh", "zsh", "dash", "ksh"})
SHELL_CODE_FLAG: Final = re.compile(r"-[a-z]*c")
SUBSTITUTION: Final = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
SUBSTITUTED: Final = "SUBST"
GROUPING: Final = "(){}"
LINE_CONTINUATION: Final = "\\\n"


@dataclass(frozen=True, slots=True)
class SimpleCommand:
    words: tuple[str, ...]
    cwd: str
    code: str = ""
    written: str = ""


@dataclass(frozen=True, slots=True)
class _Scope:
    cwd: str
    known: Mapping[str, str]
    depth: int


def _heredocs(command: str) -> tuple[str, list[tuple[str, str]]]:
    text = strip_heredoc_bodies(command)
    kept = text.splitlines()
    bodies: list[tuple[str, str]] = []
    position = 0
    opener = ""
    removed: list[str] = []
    for line in command.splitlines():
        if position < len(kept) and line == kept[position]:
            bodies = [*bodies, (opener, "\n".join(removed))] if removed else bodies
            opener, removed, position = line, [], position + 1
            continue
        removed = [*removed, line]
    found = [*bodies, (opener, "\n".join(removed))] if removed else bodies
    return HEREDOC_START.sub(" ", text) if found else text, found


def _split(segment: str) -> list[str]:
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def _clean(word: str) -> str:
    if not word.strip(GROUPING):
        return ""
    opened = word.lstrip("({") if word.count("(") > word.count(")") else word
    return opened.rstrip(")}") if opened.count(")") > opened.count("(") else opened


def _placeholder(match: re.Match[str]) -> str:
    inner = (match.group(1) or match.group(2) or "").split()
    looks_up = inner[:1] == ["which"] or inner[:2] == ["command", "-v"]
    return inner[-1] if looks_up else SUBSTITUTED


def _words(segment: str, known: Mapping[str, str]) -> tuple[str, ...]:
    flat = SUBSTITUTION.sub(_placeholder, segment)
    cleaned = (_clean(expand(word, known)) for word in _split(flat))
    return tuple(word for word in cleaned if word)


def _nested_scripts(words: tuple[str, ...]) -> tuple[str, ...]:
    names = [os.path.basename(word) for word in words]
    found = [
        words[index + 1]
        for index, word in enumerate(words[:-1])
        if SHELL_CODE_FLAG.fullmatch(word) and SHELLS & set(names[:index])
    ]
    remote = [" ".join(words[1:])] if names[:1] in (["ssh"], ["eval"]) else []
    return (*found, *remote)


def _substitutions(segment: str) -> tuple[str, ...]:
    return tuple(
        inner
        for match in SUBSTITUTION.finditer(segment)
        if (inner := match.group(1) or match.group(2) or "").strip()
    )


def _heredoc_commands(opener: str, body: str, scope: _Scope) -> list[SimpleCommand]:
    feeders = [command_head(words)[0] for words in line_segments(opener)]
    if any(name in CODE_INTERPRETERS for name in feeders):
        return [SimpleCommand(("python3",), scope.cwd, body)]
    if any(name in DATA_SINKS for name in feeders):
        return [SimpleCommand((), scope.cwd, written=body)]
    return _expand(body, scope)


def _segment_commands(
    segment: str, words: tuple[str, ...], scope: _Scope
) -> list[SimpleCommand]:
    inner = (*_nested_scripts(words), *_substitutions(segment))
    nested = [found for script in inner for found in _expand(script, scope)]
    return [SimpleCommand(words, scope.cwd), *nested]


def _expand(command: str, scope: _Scope) -> list[SimpleCommand]:
    if scope.depth > MAX_DEPTH:
        return []
    text, bodies = _heredocs(command.replace(LINE_CONTINUATION, " "))
    inner = _Scope(scope.cwd, scope.known, scope.depth + 1)
    found: list[SimpleCommand] = []
    for segment, _ in operator_segments(text):
        words = _words(segment, inner.known)
        known = assignments(list(words), inner.known)
        if known is not None:
            inner = _Scope(inner.cwd, known, inner.depth)
        if words[:1] == ("cd",) and len(words) > 1:
            cwd = os.path.join(inner.cwd, words[1])
            inner = _Scope(cwd, inner.known, inner.depth)
        found = [*found, *_segment_commands(segment, words, inner)]
    fed = [c for opener, body in bodies for c in _heredoc_commands(opener, body, inner)]
    return [*found, *fed]


def expanded_commands(command: str, cwd: str) -> tuple[SimpleCommand, ...]:
    return tuple(_expand(command, _Scope(cwd, {}, 0)))
