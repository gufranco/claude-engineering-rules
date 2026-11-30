from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from _lib.hardware_actions import HardwareAction
from _lib.hardware_tools import (
    ARTIFACT_SUFFIXES,
    PORT_FLAGS,
    PORT_VARIABLES,
    SERIAL_DEVICE,
    ActionKind,
)

HASH_CHUNK_BYTES: Final = 1 << 20
DEFAULT_IDF_BUILD: Final = "build"
IDF_METADATA: Final = "flasher_args.json"
EFINITY_OUTPUT: Final = "outflow"
UNNAMED_DEVICE: Final = "not named, so the tool picks one"
WORD_SEPARATOR: Final = re.compile(r"[\s:]+")


class EvidenceError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Artifact:
    path: str
    size: int
    sha256: str


def _option(args: tuple[str, ...], *names: str) -> str:
    pairs = zip(args, args[1:], strict=False)
    return next((value for flag, value in pairs if flag in names), "")


def _idf_artifacts(action: HardwareAction) -> tuple[str, ...]:
    project = os.path.join(
        action.command.cwd, _option(action.args, "-C", "--project-dir")
    )
    build = _option(action.args, "-B", "--build-dir") or DEFAULT_IDF_BUILD
    folder = Path(project) / build
    try:
        data = json.loads((folder / IDF_METADATA).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise EvidenceError(f"artifact list unreadable: {error}") from error
    files = data.get("flash_files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        raise EvidenceError(f"artifact list in {folder / IDF_METADATA} is unusable")
    return tuple(str(folder / str(name)) for name in files.values())


def _efinity_artifacts(action: HardwareAction) -> tuple[str, ...]:
    project = next((arg for arg in action.args if not arg.startswith("-")), "")
    image = f"{Path(project).stem}.hex"
    return (os.path.join(action.command.cwd, EFINITY_OUTPUT, image),)


def _argument_file(path: str) -> list[str]:
    try:
        return shlex.split(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _named_artifacts(action: HardwareAction) -> tuple[str, ...]:
    words: list[str] = []
    for arg in action.args:
        if arg.startswith("@"):
            words = [
                *words,
                *_argument_file(os.path.join(action.command.cwd, arg[1:])),
            ]
            continue
        words = [*words, *WORD_SEPARATOR.split(arg)]
    return tuple(
        os.path.join(action.command.cwd, word)
        for word in words
        if word.lower().endswith(ARTIFACT_SUFFIXES)
    )


def artifact_paths(action: HardwareAction) -> tuple[str, ...]:
    if action.artifacts:
        return action.artifacts
    if action.kind is ActionKind.WRITE and action.tool == "idf":
        return _idf_artifacts(action)
    if action.tool == "efx_run":
        return _efinity_artifacts(action)
    return _named_artifacts(action)


def _identity(path: str) -> Artifact:
    digest = hashlib.sha256()
    size = 0
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(HASH_CHUNK_BYTES), b""):
                digest.update(chunk)
                size += len(chunk)
    except OSError as error:
        raise EvidenceError(f"artifact could not be read: {error}") from error
    return Artifact(os.path.normpath(path), size, digest.hexdigest())


def artifacts(action: HardwareAction) -> tuple[Artifact, ...]:
    paths = artifact_paths(action)
    if not paths and action.kind is ActionKind.WRITE:
        raise EvidenceError("the command names no artifact this guard can hash")
    if action.kind is not ActionKind.WRITE:
        paths = tuple(path for path in paths if os.path.isfile(path))
    return tuple(_identity(path) for path in paths)


def _assigned_port(words: tuple[str, ...]) -> str:
    pairs = [word.split("=", 1) for word in words if "=" in word]
    return next((pair[1] for pair in pairs if pair[0] in PORT_VARIABLES), "")


def device(action: HardwareAction) -> str:
    found = (SERIAL_DEVICE.search(word) for word in action.args)
    path = next((match.group(0) for match in found if match), "")
    return (
        action.device
        or _option(action.args, *PORT_FLAGS)
        or path
        or _assigned_port(action.command.words)
        or UNNAMED_DEVICE
    )
