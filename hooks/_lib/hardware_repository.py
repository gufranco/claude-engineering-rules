from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Final

GIT_TIMEOUT_SECONDS: Final = 5
MAX_VERILOG_PROBES: Final = 5
PROBE_BYTES: Final = 65536
HDL_SUFFIXES: Final = (".v", ".sv", ".vh", ".svh", ".vhd", ".vhdl")
AMBIGUOUS_SUFFIXES: Final = (".v", ".vh")
FIRMWARE_MARKERS: Final = ("sdkconfig.defaults",)
VERILOG_MODULE: Final = re.compile(r"^\s*module\s+\w+", re.MULTILINE)
PATHSPECS: Final = (
    *(f"*{suffix}" for suffix in HDL_SUFFIXES),
    *FIRMWARE_MARKERS,
    *(f"*/{marker}" for marker in FIRMWARE_MARKERS),
)


def _git_lines(root: Path, *args: str) -> tuple[str, ...]:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ()
    return tuple(line for line in result.stdout.split("\0") if line)


def tracked_files(root: Path, *pathspecs: str) -> tuple[str, ...]:
    return _git_lines(root, "ls-files", "-z", "--", *pathspecs)


def hardware_files(root: Path) -> tuple[str, ...]:
    listed = _git_lines(
        root,
        "ls-files",
        "-z",
        "--cached",
        "--others",
        "--exclude-standard",
        "--",
        *PATHSPECS,
    )
    return tuple(name for name in listed if (root / name).is_file())


def _declares_module(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            text = handle.read(PROBE_BYTES).decode("utf-8", "replace")
    except OSError:
        return False
    return VERILOG_MODULE.search(text) is not None


def hdl_files(root: Path, files: tuple[str, ...]) -> tuple[str, ...]:
    sources = tuple(name for name in files if name.endswith(HDL_SUFFIXES))
    certain = any(not name.endswith(AMBIGUOUS_SUFFIXES) for name in sources)
    probes = sources[:MAX_VERILOG_PROBES]
    if certain or any(_declares_module(root / name) for name in probes):
        return sources
    return ()


def firmware_files(files: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(name for name in files if Path(name).name in FIRMWARE_MARKERS)


def is_hardware_repository(root: Path) -> bool:
    files = hardware_files(root)
    return bool(firmware_files(files) or hdl_files(root, files))
