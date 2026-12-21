#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Final

MARKETPLACE_MANIFEST: Final = ".claude-plugin/marketplace.json"
PLUGIN_MANIFESTS: Final = (
    "plugins/compliance-pack/.claude-plugin/plugin.json",
    "plugins/ts-strictness-pack/.claude-plugin/plugin.json",
)
SEMVER: Final = re.compile(
    r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?", re.ASCII
)
USAGE: Final = "usage: sync-plugin-versions.py <semver>"

Manifest = dict[str, object]


class SyncError(Exception):
    pass


def parse_requested_version(args: list[str]) -> str:
    if not args:
        raise SyncError(USAGE)
    version = args[0]
    if SEMVER.fullmatch(version) is None:
        raise SyncError(f"not a semantic version: {version}")
    return version


def read_manifest(path: Path) -> Manifest:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SyncError(f"cannot read manifest {path}: {error}") from error
    if not isinstance(data, dict):
        raise SyncError(f"cannot read manifest {path}: not a JSON object")
    return data


def write_manifest(path: Path, manifest: Manifest) -> None:
    text = json.dumps(manifest, indent=2, ensure_ascii=False)
    path.write_text(f"{text}\n", encoding="utf-8")


def with_nested_plugin_versions(marketplace: Manifest, version: str) -> Manifest:
    plugins = marketplace.get("plugins")
    if not isinstance(plugins, list):
        return marketplace
    updated = [
        {**plugin, "version": version} if isinstance(plugin, dict) else plugin
        for plugin in plugins
    ]
    return {**marketplace, "plugins": updated}


def sync_marketplace(root: Path, version: str) -> str:
    path = root / MARKETPLACE_MANIFEST
    current = {**read_manifest(path), "version": version}
    updated = with_nested_plugin_versions(current, version)
    write_manifest(path, updated)
    plugins = updated.get("plugins")
    nested = len(plugins) if isinstance(plugins, list) else 0
    return f"{MARKETPLACE_MANIFEST} -> {version} ({nested} nested)"


def sync_plugin(root: Path, relative: str, version: str) -> str:
    path = root / relative
    write_manifest(path, {**read_manifest(path), "version": version})
    return f"{relative} -> {version}"


def sync_versions(root: Path, args: list[str]) -> list[str]:
    version = parse_requested_version(args)
    marketplace = sync_marketplace(root, version)
    plugins = [sync_plugin(root, relative, version) for relative in PLUGIN_MANIFESTS]
    return [marketplace, *plugins]


def main(argv: list[str]) -> int:
    try:
        lines = sync_versions(Path.cwd(), argv[1:])
    except SyncError as error:
        sys.stderr.write(f"sync-plugin-versions failed: {error}\n")
        return 1
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
