from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
HOOK_PATH = ROOT / "hooks" / "staged-scope-guard.py"
sys.path.insert(0, str(ROOT / "hooks"))


@pytest.fixture()
def hook(monkeypatch: pytest.MonkeyPatch):
    spec = importlib.util.spec_from_file_location("_ssg_mod", str(HOOK_PATH))
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    monkeypatch.delenv("STAGED_SCOPE_GUARD_DISABLE", raising=False)
    monkeypatch.delenv("CLAUDE_BYPASS_STATE", raising=False)
    monkeypatch.setattr("_lib.bypass.STATE_PATH", Path(os.devnull))
    return module


def test_read_command_drops_a_cwd_that_is_not_text(
    hook, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    payload = {"tool_input": {"command": "git commit -m x"}, "cwd": 7}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))

    # Act
    result = hook._read_command()

    # Assert
    assert result == ("git commit -m x", "")


def test_git_returns_none_when_git_cannot_start(
    hook, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    def missing(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", missing)

    # Act
    result = hook._git("/repo", "status")

    # Assert
    assert result is None
