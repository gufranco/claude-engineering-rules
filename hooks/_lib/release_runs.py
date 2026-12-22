from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Final

from _lib.release_surface import (
    RELEASE_STEP,
    SurfaceAction,
    SurfaceError,
    origin_repository,
    publishes,
    repository_root,
)

GH_TIMEOUT_SECONDS: Final = 15
RAW_CONTENT: Final = "Accept: application/vnd.github.raw+json"
ACCOUNT: Final = re.compile(r"gh\s+auth\s+token\s+(?:--user|-u)[=\s]+([\w-]+)")


@dataclass(frozen=True, slots=True)
class RunOrder:
    publishes: bool
    newest: int
    requested: int


def _gh(token: str, *args: str) -> str:
    environment = {**os.environ, "GH_TOKEN": token} if token else dict(os.environ)
    try:
        result = subprocess.run(
            ["gh", *args],
            capture_output=True,
            text=True,
            timeout=GH_TIMEOUT_SECONDS,
            env=environment,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SurfaceError(f"gh did not run: {type(error).__name__}") from error
    if result.returncode != 0:
        raise SurfaceError(f"gh {args[0]} exited {result.returncode}")
    return result.stdout


def _token(command: str) -> str:
    account = ACCOUNT.search(command)
    if account is None:
        raise SurfaceError("the command names no account for GH_TOKEN")
    return _gh("", "auth", "token", "--user", account.group(1)).strip()


def _object(text: str) -> dict[str, object]:
    try:
        data = json.loads(text)
    except ValueError as error:
        raise SurfaceError(f"gh answered no JSON: {error}") from error
    if not isinstance(data, dict):
        raise SurfaceError("gh answered something other than an object")
    return data


def _newest_run(runs: dict[str, object]) -> int:
    listed = runs.get("workflow_runs")
    first = listed[0] if isinstance(listed, list) and listed else None
    number = first.get("id") if isinstance(first, dict) else None
    if not isinstance(number, int):
        raise SurfaceError("the workflow lists no run")
    return number


def _run_publishes(action: SurfaceAction, repo: str, token: str, workflow: str) -> bool:
    if origin_repository(action.cwd).lower() == repo.lower():
        return publishes(repository_root(action.cwd), workflow)
    endpoint = f"repos/{repo}/contents/{workflow.split('@', 1)[0]}"
    try:
        text = _gh(token, "api", endpoint, "-H", RAW_CONTENT)
    except SurfaceError:
        return True
    return RELEASE_STEP.search(text) is not None


def run_order(action: SurfaceAction, command: str) -> RunOrder:
    repo = action.repo or origin_repository(action.cwd)
    if not (repo and action.detail.isdigit()):
        raise SurfaceError("the rerun names no run or no repository")
    token = _token(command)
    base = f"repos/{repo}/actions"
    requested = int(action.detail)
    run = _object(_gh(token, "api", f"{base}/runs/{requested}"))
    if not _run_publishes(action, repo, token, str(run.get("path") or "")):
        return RunOrder(False, requested, requested)
    query = f"branch={run.get('head_branch')}&per_page=1"
    runs = _gh(token, "api", f"{base}/workflows/{run.get('workflow_id')}/runs?{query}")
    return RunOrder(True, _newest_run(_object(runs)), requested)
