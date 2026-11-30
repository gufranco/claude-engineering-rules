#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _lib.bypass import is_bypassed  # noqa: E402
from _lib.hardware_repository import (  # noqa: E402
    firmware_files,
    hardware_files,
    hdl_files,
    tracked_files,
)
from _lib.hook_input import read_advisory_payload  # noqa: E402
from _lib.hook_profile import should_run  # noqa: E402
from _lib.project_scope import repo_root  # noqa: E402

HOOK_NAME = "hardware-session-context"
ENV_DISABLE: Final = "HARDWARE_SESSION_CONTEXT_DISABLE"
MAX_LISTED: Final = 12
HDL_STANDARDS: Final = ("rtl-fpga",)
FIRMWARE_STANDARDS: Final = ("embedded-c", "esp-idf", "firmware-update-safety")
SHARED_STANDARDS: Final = ("hw-sw-protocol", "embedded-testing", "bench-evidence")
OUTPUT_FOLDERS: Final = frozenset({"outflow", "output_files", "impl", "bitstream"})
IMAGE_SUFFIXES: Final = (".hex", ".bit", ".bin", ".sof", ".rbf", ".mcs")


def _listed(names: list[str]) -> str:
    shown = ", ".join(names[:MAX_LISTED])
    rest = len(names) - MAX_LISTED
    return f"{shown} and {rest} more" if rest > 0 else shown


def _standards(hdl: bool, firmware: bool) -> str:
    names = [
        *(HDL_STANDARDS if hdl else ()),
        *(FIRMWARE_STANDARDS if firmware else ()),
        *SHARED_STANDARDS,
    ]
    paths = ", ".join(f"~/.claude/standards/{name}.md" for name in names)
    return f"This is a hardware repository. Read the standards a change touches before editing: {paths}."


def _instructions(root: Path) -> str:
    files = list(tracked_files(root, "AGENTS.md", "*/AGENTS.md"))
    if not files:
        return ""
    return (
        f"Instruction files, each binding for its directory: {_listed(sorted(files))}."
    )


def _images(root: Path) -> str:
    specs = [f"*{suffix}" for suffix in IMAGE_SUFFIXES]
    found = [
        name
        for name in tracked_files(root, *specs)
        if Path(name).parent.name in OUTPUT_FOLDERS
    ]
    if not found:
        return ""
    projects = sorted({str(Path(name).parent.parent) for name in found})
    return (
        f"Committed build images: {_listed(found)}. An edit to any tracked file under "
        f"{_listed(projects)}, comments included, makes them stale until they are rebuilt."
    )


def _untouched_text(root: Path) -> str:
    attributes = root / ".gitattributes"
    lines = attributes.read_text("utf-8").splitlines() if attributes.is_file() else []
    fields = [line.split() for line in lines if not line.startswith("#")]
    patterns = [words[0] for words in fields if "-text" in words[1:]]
    if not patterns:
        return ""
    return (
        f"Marked -text, so no formatter and no line-ending change: {_listed(patterns)}."
    )


def _context(root: Path) -> str:
    files = hardware_files(root)
    hdl = bool(hdl_files(root, files))
    firmware = bool(firmware_files(files))
    if not (hdl or firmware):
        return ""
    parts = (
        _standards(hdl, firmware),
        _instructions(root),
        _images(root),
        _untouched_text(root),
        "A command that reaches the board asks the operator first, and a fuse write or "
        "full erase is never run here.",
    )
    return "\n".join(part for part in parts if part)


def main() -> int:
    if os.environ.get(ENV_DISABLE) == "1" or is_bypassed(HOOK_NAME):
        return 0
    if not should_run(HOOK_NAME):
        return 0
    cwd = Path(str(read_advisory_payload(HOOK_NAME).get("cwd") or os.sep))
    root = repo_root(cwd) if cwd.is_dir() else None
    text = _context(root) if root else ""
    if text:
        output = {"hookEventName": "SessionStart", "additionalContext": text}
        sys.stdout.write(json.dumps({"hookSpecificOutput": output}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
