from __future__ import annotations

import json
import os
import subprocess
import sys
import zlib
from pathlib import Path

import pytest
from faker import Faker

from _helpers.cov_env import apply_coverage_env

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "verify-release-notes.py"
PLUGIN = "@semantic-release/release-notes-generator"
CONFIG = ".releaserc.json"
GOOD_NOTES = "## 0.2.0\n\n* add a rule\n* stop a misfire\n"
FAKE_NODE = """#!{python}
import json, os, sys
payload = json.loads(sys.stdin.read())
with open(os.environ["FAKE_NODE_LOG"], "w", encoding="utf-8") as handle:
    json.dump({{"argv": sys.argv[1:], "payload": payload}}, handle)
sys.stdout.write(os.environ.get("FAKE_NODE_NOTES", ""))
sys.stderr.write(os.environ.get("FAKE_NODE_STDERR", ""))
sys.exit(int(os.environ.get("FAKE_NODE_CODE", "0")))
"""


@pytest.fixture
def fake(request: pytest.FixtureRequest) -> Faker:
    faker = Faker()
    faker.seed_instance(zlib.crc32(request.node.name.encode()))
    return faker


@pytest.fixture
def node_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "bin"
    folder.mkdir()
    node = folder / "node"
    node.write_text(FAKE_NODE.format(python=sys.executable), encoding="utf-8")
    node.chmod(0o755)
    return folder


def _root(tmp_path: Path, config: object) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / CONFIG).write_text(json.dumps(config), encoding="utf-8")
    return root


def _run(
    root: Path, path: Path, *args: str, **fake_node: str
) -> subprocess.CompletedProcess[str]:
    env = apply_coverage_env(dict(os.environ))
    log = str(root.parent / "node-log.json")
    extra = {f"FAKE_NODE_{key.upper()}": value for key, value in fake_node.items()}
    env = {**env, "PATH": f"{path}{os.pathsep}{env['PATH']}", "FAKE_NODE_LOG": log}
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=root,
        env={**env, **extra},
        timeout=60,
        check=False,
    )


def _node_log(root: Path) -> dict[str, object]:
    data = json.loads((root.parent / "node-log.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


@pytest.mark.parametrize(
    ("entry", "preset"),
    [
        (PLUGIN, "angular"),
        ([PLUGIN], "angular"),
        ([PLUGIN, {"preset": "conventionalcommits"}], "conventionalcommits"),
    ],
)
def test_the_configured_preset_is_reported_after_a_good_render(
    tmp_path: Path, node_dir: Path, entry: object, preset: str
) -> None:
    # Arrange
    root = _root(tmp_path, {"plugins": ["other", entry]})

    # Act
    result = _run(root, node_dir, notes=GOOD_NOTES)

    # Assert
    assert result.returncode == 0
    assert result.stdout == f'release notes render with preset "{preset}"\n'


def test_the_plugin_options_and_sample_release_reach_the_generator(
    tmp_path: Path, node_dir: Path, fake: Faker
) -> None:
    # Arrange
    options = {"preset": "conventionalcommits", "writerOpts": {"key": fake.word()}}
    root = _root(tmp_path, {"plugins": [[PLUGIN, options]]})

    # Act
    _run(root, node_dir, notes=GOOD_NOTES)

    # Assert
    log = _node_log(root)
    payload = log["payload"]
    assert isinstance(payload, dict)
    context = payload["context"]
    assert isinstance(context, dict)
    assert log["argv"][:1] == ["--input-type=module"]
    assert payload["pluginConfig"] == options
    assert context["cwd"] == str(root)
    assert context["nextRelease"] == {
        "gitTag": "v0.2.0",
        "version": "0.2.0",
        "type": "minor",
    }
    assert [commit["subject"] for commit in context["commits"]] == [
        "add a rule",
        "stop a misfire",
        "cut startup cost",
    ]


def test_print_shows_the_notes_before_the_preset_line(
    tmp_path: Path, node_dir: Path
) -> None:
    # Arrange
    root = _root(tmp_path, {"plugins": [PLUGIN]})

    # Act
    result = _run(root, node_dir, "--print", notes=GOOD_NOTES)

    # Assert
    assert (
        result.stdout == f'{GOOD_NOTES}\nrelease notes render with preset "angular"\n'
    )


@pytest.mark.parametrize(
    ("notes", "message"),
    [
        ("", "the generator produced empty release notes"),
        ("  \n", "the generator produced empty release notes"),
        (
            "* add a rule only",
            "rendered notes omitted expected commits: stop a misfire",
        ),
        (
            "nothing",
            "rendered notes omitted expected commits: add a rule, stop a misfire",
        ),
    ],
)
def test_notes_that_are_empty_or_miss_a_commit_fail(
    tmp_path: Path, node_dir: Path, notes: str, message: str
) -> None:
    # Arrange
    root = _root(tmp_path, {"plugins": [PLUGIN]})

    # Act
    result = _run(root, node_dir, notes=notes)

    # Assert
    assert result.returncode == 1
    assert result.stderr == f"verify-release-notes failed: {message}\n"


def test_a_generator_that_fails_reports_its_error(
    tmp_path: Path, node_dir: Path, fake: Faker
) -> None:
    # Arrange
    root = _root(tmp_path, {"plugins": [PLUGIN]})
    reason = fake.sentence()

    # Act
    result = _run(root, node_dir, code="3", stderr=f"{reason}\n")

    # Assert
    assert result.returncode == 1
    assert result.stderr == (
        f"verify-release-notes failed: the release notes generator exited 3: {reason}\n"
    )


def test_without_node_on_the_path_the_check_fails(tmp_path: Path) -> None:
    # Arrange
    root = _root(tmp_path, {"plugins": [PLUGIN]})
    empty = tmp_path / "empty"
    empty.mkdir()
    env = {**apply_coverage_env(dict(os.environ)), "PATH": str(empty)}

    # Act
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True,
        text=True,
        cwd=root,
        env=env,
        timeout=60,
        check=False,
    )

    # Assert
    assert result.returncode == 1
    assert result.stderr.startswith("verify-release-notes failed: node did not start: ")


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ({}, f"{PLUGIN} is not configured in {CONFIG}"),
        ({"plugins": "x"}, f"{PLUGIN} is not configured in {CONFIG}"),
        ([], f"{PLUGIN} is not configured in {CONFIG}"),
    ],
)
def test_a_config_without_the_plugin_fails(
    tmp_path: Path, node_dir: Path, config: object, message: str
) -> None:
    # Arrange
    root = _root(tmp_path, config)

    # Act
    result = _run(root, node_dir, notes=GOOD_NOTES)

    # Assert
    assert result.returncode == 1
    assert result.stderr == f"verify-release-notes failed: {message}\n"


def test_an_unreadable_config_fails_and_names_it(
    tmp_path: Path, node_dir: Path
) -> None:
    # Arrange
    root = tmp_path / "repo"
    root.mkdir()
    (root / CONFIG).write_text("{not json", encoding="utf-8")

    # Act
    result = _run(root, node_dir, notes=GOOD_NOTES)

    # Assert
    assert result.returncode == 1
    assert result.stderr.startswith(
        f"verify-release-notes failed: cannot read {root / CONFIG}: "
    )
