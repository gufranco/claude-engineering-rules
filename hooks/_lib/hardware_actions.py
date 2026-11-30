from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

from _lib.hardware_classify import SEVERITY, tool_use
from _lib.hardware_profile import gates_script, rule_for
from _lib.hardware_python import UNKNOWN, PythonUse, python_use
from _lib.hardware_repository import is_hardware_repository
from _lib.hardware_scripts import (
    ScriptRun,
    ScriptUnreadableError,
    executed,
    python_code,
    read_script,
    script_run,
    unwrapped,
)
from _lib.hardware_tools import (
    EXEC_FLAGS,
    FINDERS,
    INERT_HEADS,
    INERT_UV_VERBS,
    MAKE_WRITE_TARGETS,
    SCRIPT_ERASE_VERBS,
    SCRIPT_WRITE_VERBS,
    SERIAL_DEVICE,
    TOOL_MENTION,
    ActionKind,
)
from _lib.project_scope import repo_root
from _lib.shell_expansion import SimpleCommand, expanded_commands
from _lib.test_paths import is_test_file

__all__ = ["HardwareAction", "ScriptUnreadableError", "hardware_actions", "severity"]

MAX_SCRIPT_DEPTH: Final = 4
MAX_PYTHON_MODULES: Final = 20
ACK_FLAG: Final = "--ack"
DEVICE_TOOL: Final = "a serial port"


@dataclass(frozen=True, slots=True)
class HardwareAction:
    kind: ActionKind
    tool: str
    command: SimpleCommand
    args: tuple[str, ...]
    artifacts: tuple[str, ...] = ()
    device: str = ""


@dataclass(frozen=True, slots=True)
class _Python:
    text: str
    folder: Path
    direct_only: bool
    command: SimpleCommand
    depth: int


def _inert(words: tuple[str, ...]) -> bool:
    head = os.path.basename(words[0])
    if head in FINDERS and EXEC_FLAGS & set(words):
        return False
    if head.startswith("#") or head in INERT_HEADS:
        return True
    if head == "uv":
        return words[1:2] != () and words[1] in INERT_UV_VERBS
    return head == "command" and words[1:2] in (("-v",), ("-V",))


def _tool_actions(
    command: SimpleCommand, words: tuple[str, ...]
) -> list[HardwareAction]:
    used = tool_use(words)
    if used is None:
        return []
    name, kind, args = used
    return [HardwareAction(kind, name, command, args)]


def _device_actions(
    command: SimpleCommand, words: tuple[str, ...]
) -> list[HardwareAction]:
    if not any(SERIAL_DEVICE.search(word) for word in words):
        return []
    return [HardwareAction(ActionKind.CONTACT, DEVICE_TOOL, command, words)]


def _verb_kind(verb: str) -> ActionKind:
    if SCRIPT_ERASE_VERBS.fullmatch(verb):
        return ActionKind.FORBIDDEN
    if SCRIPT_WRITE_VERBS.fullmatch(verb):
        return ActionKind.WRITE
    return ActionKind.CONTACT


def _gated_action(command: SimpleCommand, run: ScriptRun) -> HardwareAction:
    verb = next((arg for arg in run.args if not arg.startswith("-")), "")
    rule = rule_for(run.path, verb)
    if rule is None:
        return HardwareAction(_verb_kind(verb), run.path.name, command, run.args)
    root = repo_root(run.path.parent) or run.path.parent
    artifacts = tuple(str(root / name) for name in rule.artifacts)
    return HardwareAction(
        rule.kind, run.path.name, command, run.args, artifacts, rule.device
    )


def _mentions(command: SimpleCommand, text: str, name: str) -> list[HardwareAction]:
    if not TOOL_MENTION.search(text):
        return []
    return [HardwareAction(ActionKind.CONTACT, name, command, ())]


def _argv_actions(argv: tuple[str, ...], source: _Python) -> list[HardwareAction]:
    cwd, depth = source.command.cwd, source.depth + 1
    found = hardware_actions(shlex.join(argv), cwd, depth)
    return list(found or hardware_actions(shlex.join((UNKNOWN, *argv)), cwd, depth))


def _use_actions(use: PythonUse, source: _Python) -> list[HardwareAction]:
    run = [a for argv in use.argvs for a in _argv_actions(argv, source)]
    cwd = source.command.cwd
    shells = [
        action
        for text in use.shells
        for action in hardware_actions(text, cwd, source.depth + 1)
    ]
    opened = HardwareAction(ActionKind.CONTACT, DEVICE_TOOL, source.command, ())
    return [*run, *shells, *([opened] if use.opens_device else [])]


def _local_modules(use: PythonUse, folder: Path) -> list[Path]:
    parts = [origin.split(".") for origin in use.imports]
    bases = [folder.joinpath(*p[:n]) for p in parts for n in range(1, len(p) + 1)]
    files = [base.with_suffix(".py") for base in bases]
    packages = [base / "__init__.py" for base in bases]
    return [path for path in (*files, *packages) if path.is_file()]


def _python_actions(source: _Python) -> list[HardwareAction]:
    pending: list[tuple[str, Path]] = [(source.text, source.folder)]
    seen: frozenset[Path] = frozenset()
    found: list[HardwareAction] = []
    while pending and len(seen) <= MAX_PYTHON_MODULES:
        (text, folder), pending = pending[0], pending[1:]
        try:
            use = python_use(text, source.direct_only)
        except (SyntaxError, ValueError):
            found = [*found, *_mentions(source.command, text, "a Python script")]
            continue
        found = [*found, *_use_actions(use, source)]
        fresh = [p for p in _local_modules(use, folder) if p not in seen]
        seen = seen | frozenset(fresh)
        read = [(read_script(path), path.parent) for path in dict.fromkeys(fresh)]
        pending = [*pending, *((s.text, parent) for s, parent in read if s)]
    return found


def _is_python_test(path: Path) -> bool:
    return path.name.startswith("test_") or is_test_file(path)


def _script_actions(
    command: SimpleCommand, run: ScriptRun, depth: int
) -> list[HardwareAction]:
    script = read_script(run.path)
    if script is None:
        return []
    acknowledged = any(arg.split("=", 1)[0] == ACK_FLAG for arg in run.args)
    if ACK_FLAG in script.text and (acknowledged or gates_script(run.path)):
        return [_gated_action(command, run)] if acknowledged else []
    if script.shell:
        found = list(hardware_actions(script.text, command.cwd, depth + 1))
    elif script.python:
        direct = _is_python_test(run.path)
        source = _Python(script.text, run.path.parent, direct, command, depth)
        found = _python_actions(source)
    else:
        found = _mentions(command, script.text, run.path.name)
    return [replace(action, args=(*action.args, *run.args)) for action in found]


def _make_actions(
    command: SimpleCommand, words: tuple[str, ...]
) -> list[HardwareAction]:
    if os.path.basename(words[0]) not in ("make", "gmake"):
        return []
    targets = [word for word in words[1:] if not word.startswith("-")]
    erases = any(SCRIPT_ERASE_VERBS.fullmatch(target) for target in targets)
    writes = any(MAKE_WRITE_TARGETS.fullmatch(target) for target in targets)
    if not (erases or writes) or not is_hardware_repository(Path(command.cwd)):
        return []
    kind = ActionKind.FORBIDDEN if erases else ActionKind.WRITE
    return [HardwareAction(kind, "make", command, words[1:])]


def _code_actions(
    command: SimpleCommand, code: str, depth: int
) -> list[HardwareAction]:
    if not code:
        return []
    return _python_actions(_Python(code, Path(command.cwd), False, command, depth))


def _command_actions(command: SimpleCommand, depth: int) -> list[HardwareAction]:
    words = executed(command)
    if not words or depth > MAX_SCRIPT_DEPTH or (_inert(words) and not command.code):
        return []
    run = script_run(command)
    if run is not None and run.path.is_file():
        scripted = _script_actions(command, run, depth)
        gated = gates_script(run.path) if ACK_FLAG not in run.args else False
        if scripted or gated:
            return scripted
    code = command.code or python_code(unwrapped(words))
    found = (
        _tool_actions(command, words)
        or _make_actions(command, words)
        or _code_actions(command, code, depth)
        or _device_actions(command, words)
    )
    return [action for action in found if action.kind is not ActionKind.PASSIVE]


def _written_actions(
    commands: tuple[SimpleCommand, ...], cwd: str, depth: int
) -> list[HardwareAction]:
    runs = [run for simple in commands if (run := script_run(simple)) is not None]
    fresh = [run for run in runs if not run.path.exists()]
    if not fresh or depth > MAX_SCRIPT_DEPTH:
        return []
    python = any(run.path.suffix == ".py" for run in fresh)
    texts = [(simple, simple.written) for simple in commands if simple.written]
    return [
        action
        for simple, text in texts
        for action in (
            _code_actions(simple, text, depth)
            if python
            else hardware_actions(text, cwd, depth + 1)
        )
    ]


def hardware_actions(
    command: str, cwd: str, depth: int = 0
) -> tuple[HardwareAction, ...]:
    commands = expanded_commands(command, cwd)
    found = [a for simple in commands for a in _command_actions(simple, depth)]
    return (*found, *_written_actions(commands, cwd, depth))


def severity(action: HardwareAction) -> int:
    return SEVERITY.index(action.kind)
