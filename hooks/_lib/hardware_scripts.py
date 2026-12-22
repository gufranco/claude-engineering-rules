from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from _lib.hardware_tools import (
    PYTHON_VALUE_FLAGS,
    SHELL_KEYWORDS,
    TEXT_INTERPRETERS,
    TEXT_SUFFIXES,
    WRAPPER_OPERAND,
    WRAPPERS,
)
from _lib.shell_expansion import SHELLS, SimpleCommand

MAX_SCRIPT_BYTES: Final = 1 << 20
ASSIGNMENT: Final = re.compile(r"[A-Za-z_]\w*=.*", re.DOTALL)
SOURCE_HEADS: Final = SHELLS | {"source", "."}
UV_HEADS: Final = frozenset({"uv", "uvx", "pipx"})
PYTHON_SUFFIXES: Final = (".py", ".pyw")
SHELL_SUFFIXES: Final = (".sh", ".bash", ".zsh")
STDIN_OPERAND: Final = "-"


class ScriptUnreadableError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class ScriptRun:
    path: Path
    args: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ScriptText:
    text: str
    shell: bool = False
    python: bool = False


def executed(command: SimpleCommand) -> tuple[str, ...]:
    words = command.words
    while words and (words[0] in SHELL_KEYWORDS or ASSIGNMENT.fullmatch(words[0])):
        words = words[1:]
    return words


def _head(words: tuple[str, ...]) -> str:
    return os.path.basename(words[0]) if words else ""


def unwrapped(words: tuple[str, ...]) -> tuple[str, ...]:
    while _head(words) in WRAPPERS:
        valued, words = WRAPPERS[_head(words)], words[1:]
        while words and WRAPPER_OPERAND.fullmatch(words[0]):
            words = words[2:] if words[0] in valued else words[1:]
    return words


def is_python(words: tuple[str, ...]) -> bool:
    return _head(words).startswith("python")


def python_code(words: tuple[str, ...]) -> str:
    if not is_python(words) or "-c" not in words:
        return ""
    return " ".join(words[words.index("-c") + 1 :][:1])


def _first_operand(
    words: tuple[str, ...], value_flags: frozenset[str] = frozenset()
) -> int | None:
    skip = False
    for index, word in enumerate(words[1:], start=1):
        if word == STDIN_OPERAND and not skip:
            return None
        if skip or word.startswith("-"):
            skip = not skip and word in value_flags
            continue
        return index
    return None


def _module_path(name: str, cwd: str) -> Path:
    base = Path(cwd, *name.split("."))
    package = base / "__main__.py"
    return package if package.is_file() else base.with_suffix(".py")


def _run_at(words: tuple[str, ...], index: int | None, cwd: str) -> ScriptRun | None:
    if index is None:
        return None
    path = Path(os.path.normpath(os.path.join(cwd, words[index])))
    return ScriptRun(path, words[index + 1 :])


def _python_run(words: tuple[str, ...], cwd: str) -> ScriptRun | None:
    if "-c" in words:
        return None
    if "-m" in words[:-1]:
        index = words.index("-m") + 1
        return ScriptRun(_module_path(words[index], cwd), words[index + 1 :])
    return _run_at(words, _first_operand(words, PYTHON_VALUE_FLAGS), cwd)


def _uv_run(words: tuple[str, ...], cwd: str) -> ScriptRun | None:
    for index, word in enumerate(words):
        if _head((word,)).startswith("python"):
            return _python_run(words[index:], cwd)
        if word.endswith(PYTHON_SUFFIXES):
            return _run_at(words, index, cwd)
    return None


def script_run(command: SimpleCommand) -> ScriptRun | None:
    words = unwrapped(executed(command))
    head = _head(words)
    if not words:
        return None
    if head in SOURCE_HEADS or head in TEXT_INTERPRETERS:
        return _run_at(words, _first_operand(words), command.cwd)
    if is_python(words):
        return _python_run(words, command.cwd)
    if head in UV_HEADS:
        return _uv_run(words, command.cwd)
    direct = "/" in words[0] or words[0].endswith((*SHELL_SUFFIXES, *PYTHON_SUFFIXES))
    return _run_at(words, 0, command.cwd) if direct else None


def _interpreter(text: str) -> str:
    first = text.split("\n", 1)[0]
    words = first[2:].split() if first.startswith("#!") else []
    names = [os.path.basename(word) for word in words if not word.startswith("-")]
    return next((name for name in names if name != "env"), "")


def read_script(path: Path) -> ScriptText | None:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ScriptUnreadableError(f"{path} could not be read: {error}") from error
    if b"\0" in data:
        return None
    text = data.decode("utf-8", "replace")
    interpreter = _interpreter(text)
    shell = path.suffix in SHELL_SUFFIXES or interpreter in SHELLS
    python = path.suffix in PYTHON_SUFFIXES or interpreter.startswith("python")
    if not (shell or python or interpreter or path.suffix in TEXT_SUFFIXES):
        return None
    if len(data) > MAX_SCRIPT_BYTES:
        raise ScriptUnreadableError(f"{path} could not be read: larger than 1 MiB")
    return ScriptText(text, shell, python and not shell)
