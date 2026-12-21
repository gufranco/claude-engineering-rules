from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Final

UNSAFE_CHARACTER: Final = re.compile(r"[^a-zA-Z0-9_-]")
SAFE_SUFFIX: Final = re.compile(r"[a-zA-Z0-9_-]+")
GIT_DIR_NAME: Final = ".git"
GIT_TIMEOUT_S: Final = 60.0
REMOVE_TIMEOUT_S: Final = 1800.0
NOT_STARTED_CODE: Final = 127
TIMED_OUT_CODE: Final = 124

Done = subprocess.CompletedProcess[str]


def run_git(where: str, *args: str, timeout: float = GIT_TIMEOUT_S) -> Done:
    command = ["git", "-C", where, *args]
    try:
        return subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            command, TIMED_OUT_CODE, "", f"timed out after {timeout:g} s"
        )
    except OSError as error:
        return subprocess.CompletedProcess(
            command, NOT_STARTED_CODE, "", f"git did not start: {error}"
        )


def safe_name(name: str) -> str:
    return UNSAFE_CHARACTER.sub("-", name)


def main_root(cwd: str) -> Path | None:
    done = run_git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    common = Path(done.stdout.strip())
    if done.returncode != 0 or common.name != GIT_DIR_NAME:
        return None
    return Path(os.path.realpath(common.parent))


def sibling_path(root: Path, name: str) -> Path:
    return root.parent / f"{root.name}-{safe_name(name)}"


def is_sibling(path: Path, root: Path) -> bool:
    resolved = Path(os.path.realpath(path))
    prefix = f"{root.name}-"
    suffix = resolved.name.removeprefix(prefix)
    return (
        resolved.parent == root.parent
        and resolved.name.startswith(prefix)
        and SAFE_SUFFIX.fullmatch(suffix) is not None
    )
