from __future__ import annotations

import json
import os
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Final

from _lib.hardware_tools import ActionKind

PROFILE_ENV: Final = "CLAUDE_HARDWARE_PROFILE"
DEFAULT_PROFILE: Final = "~/.claude/hardware-profile.json"


class HardwareProfileError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ScriptRule:
    script: str
    verb: str
    kind: ActionKind
    artifacts: tuple[str, ...]
    device: str


def _text(entry: dict[str, object], key: str, default: str | None = None) -> str:
    value = entry.get(key, default)
    if not isinstance(value, str):
        raise HardwareProfileError(f"{key} is not a string")
    return value


def _rule(entry: object) -> ScriptRule:
    if not isinstance(entry, dict):
        raise HardwareProfileError("a script entry is not an object")
    artifacts = entry.get("artifacts", [])
    if not isinstance(artifacts, list):
        raise HardwareProfileError("artifacts is not a list")
    try:
        kind = ActionKind(_text(entry, "kind"))
    except ValueError as error:
        raise HardwareProfileError(f"kind: {error}") from error
    return ScriptRule(
        _text(entry, "script"),
        _text(entry, "verb"),
        kind,
        tuple(str(name) for name in artifacts),
        _text(entry, "device", ""),
    )


def script_rules() -> tuple[ScriptRule, ...]:
    source = Path(os.environ.get(PROFILE_ENV) or DEFAULT_PROFILE).expanduser()
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ()
    except (OSError, ValueError) as error:
        raise HardwareProfileError(str(error)) from error
    entries = data.get("scripts") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise HardwareProfileError("scripts is not a list")
    return tuple(_rule(entry) for entry in entries)


def rule_for(script: Path, verb: str) -> ScriptRule | None:
    return next(
        (
            rule
            for rule in script_rules()
            if rule.verb == verb and fnmatch(str(script), rule.script)
        ),
        None,
    )


def gates_script(script: Path) -> bool:
    return any(fnmatch(str(script), rule.script) for rule in script_rules())
