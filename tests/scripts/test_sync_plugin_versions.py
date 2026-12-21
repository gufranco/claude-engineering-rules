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

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sync-plugin-versions.py"
MARKETPLACE = ".claude-plugin/marketplace.json"
PLUGINS = (
    "plugins/compliance-pack/.claude-plugin/plugin.json",
    "plugins/ts-strictness-pack/.claude-plugin/plugin.json",
)


@pytest.fixture
def fake(request: pytest.FixtureRequest) -> Faker:
    faker = Faker()
    faker.seed_instance(zlib.crc32(request.node.name.encode()))
    return faker


def _write(root: Path, relative: str, value: object) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _read(root: Path, relative: str) -> dict[str, object]:
    data = json.loads((root / relative).read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _fixture(root: Path, marketplace: dict[str, object], fake: Faker) -> Path:
    _write(root, MARKETPLACE, marketplace)
    for relative in PLUGINS:
        _write(root, relative, {"name": fake.slug(), "version": "0.0.1"})
    return root


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=root,
        env=apply_coverage_env(dict(os.environ)),
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ((), "usage: sync-plugin-versions.py <semver>"),
        (("v1",), "not a semantic version: v1"),
        (("1.2",), "not a semantic version: 1.2"),
    ],
)
def test_a_missing_or_malformed_version_fails_with_its_reason(
    tmp_path: Path, args: tuple[str, ...], message: str
) -> None:
    # Arrange
    root = tmp_path

    # Act
    result = _run(root, *args)

    # Assert
    assert result.returncode == 1
    assert result.stderr == f"sync-plugin-versions failed: {message}\n"


def test_every_manifest_and_nested_plugin_gets_the_version(
    tmp_path: Path, fake: Faker
) -> None:
    # Arrange
    names = [fake.slug(), fake.slug()]
    marketplace = {"name": fake.slug(), "plugins": [{"name": n} for n in names]}
    root = _fixture(tmp_path, marketplace, fake)

    # Act
    result = _run(root, "1.2.3-rc.1+build.5")

    # Assert
    assert result.returncode == 0
    assert result.stdout.splitlines() == [
        f"{MARKETPLACE} -> 1.2.3-rc.1+build.5 (2 nested)",
        *(f"{relative} -> 1.2.3-rc.1+build.5" for relative in PLUGINS),
    ]
    assert _read(root, MARKETPLACE) == {
        "name": marketplace["name"],
        "plugins": [{"name": n, "version": "1.2.3-rc.1+build.5"} for n in names],
        "version": "1.2.3-rc.1+build.5",
    }
    assert [_read(root, relative)["version"] for relative in PLUGINS] == [
        "1.2.3-rc.1+build.5",
        "1.2.3-rc.1+build.5",
    ]


def test_manifests_are_written_with_two_space_indent_and_a_final_newline(
    tmp_path: Path, fake: Faker
) -> None:
    # Arrange
    name = fake.slug()
    root = _fixture(tmp_path, {"name": name, "plugins": []}, fake)

    # Act
    _run(root, "2.0.0")

    # Assert
    text = (root / MARKETPLACE).read_text(encoding="utf-8")
    expected = f'{{\n  "name": "{name}",\n  "plugins": [],\n  "version": "2.0.0"\n}}\n'
    assert text == expected


@pytest.mark.parametrize("plugins", [None, {"name": "not-a-list"}, "abc"])
def test_a_marketplace_without_a_plugin_list_counts_zero_nested(
    tmp_path: Path, fake: Faker, plugins: object
) -> None:
    # Arrange
    marketplace = {"name": fake.slug()} | (
        {} if plugins is None else {"plugins": plugins}
    )
    root = _fixture(tmp_path, marketplace, fake)

    # Act
    result = _run(root, "3.0.0")

    # Assert
    assert result.stdout.splitlines()[0] == f"{MARKETPLACE} -> 3.0.0 (0 nested)"
    assert _read(root, MARKETPLACE) == marketplace | {"version": "3.0.0"}


@pytest.mark.parametrize("content", [None, "{not json", "[1, 2]"])
def test_a_manifest_that_cannot_be_read_fails_and_names_it(
    tmp_path: Path, content: str | None
) -> None:
    # Arrange
    if content is not None:
        (tmp_path / ".claude-plugin").mkdir()
        (tmp_path / MARKETPLACE).write_text(content, encoding="utf-8")

    # Act
    result = _run(tmp_path, "1.0.0")

    # Assert
    assert result.returncode == 1
    assert result.stderr.startswith(
        f"sync-plugin-versions failed: cannot read manifest {tmp_path / MARKETPLACE}: "
    )
