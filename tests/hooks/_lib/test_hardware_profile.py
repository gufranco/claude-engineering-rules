from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.hardware_profile import (  # noqa: E402
    PROFILE_ENV,
    HardwareProfileError,
    rule_for,
    script_rules,
)
from _lib.hardware_tools import ActionKind  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_the_example_profile_is_valid(monkeypatch):
    # Arrange
    monkeypatch.setenv(PROFILE_ENV, str(REPO_ROOT / "hardware-profile.example.json"))

    # Act
    rules = script_rules()

    # Assert
    assert [rule.kind for rule in rules] == [ActionKind.WRITE, ActionKind.CONTACT]


def test_a_rule_is_found_by_script_and_verb(monkeypatch):
    # Arrange
    monkeypatch.setenv(PROFILE_ENV, str(REPO_ROOT / "hardware-profile.example.json"))
    script = Path("/srv/example-board/scripts/logic.sh")

    # Act
    found = (rule_for(script, "program"), rule_for(script, "other"))

    # Assert
    assert [rule.verb if rule else None for rule in found] == ["program", None]


def test_artifacts_that_are_not_a_list_are_refused(monkeypatch, tmp_path):
    # Arrange
    entry = {"script": "*", "verb": "x", "kind": "write", "artifacts": "core.hex"}
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"scripts": [entry]}), encoding="utf-8")
    monkeypatch.setenv(PROFILE_ENV, str(profile))

    # Act
    with pytest.raises(HardwareProfileError) as raised:
        script_rules()

    # Assert
    assert str(raised.value) == "artifacts is not a list"
