#!/usr/bin/env python3
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Final

CONFIG_PATH: Final = ".releaserc.json"
PLUGIN_NAME: Final = "@semantic-release/release-notes-generator"
DEFAULT_PRESET: Final = "angular"
PRINT_FLAG: Final = "--print"
NODE_TIMEOUT_S: Final = 120.0
EXPECTED_SUBJECTS: Final = ("add a rule", "stop a misfire")
BRIDGE: Final = (
    'import { readFileSync } from "node:fs";\n'
    f'import {{ generateNotes }} from "{PLUGIN_NAME}";\n'
    'const { pluginConfig, context } = JSON.parse(readFileSync(0, "utf8"));\n'
    "const logger = { log() {}, error() {} };\n"
    "process.stdout.write(await generateNotes(pluginConfig, { ...context, logger }));\n"
)
SAMPLE_COMMITS: Final = (
    {
        "hash": "0000000000000000000000000000000000000001",
        "message": "feat(rules): add a rule\n\nBody text.",
        "subject": "add a rule",
        "committerDate": "2026-01-01",
    },
    {
        "hash": "0000000000000000000000000000000000000002",
        "message": "fix(hooks): stop a misfire",
        "subject": "stop a misfire",
        "committerDate": "2026-01-02",
    },
    {
        "hash": "0000000000000000000000000000000000000003",
        "message": "perf(hooks): cut startup cost\n\nBREAKING CHANGE: removes a bypass.",
        "subject": "cut startup cost",
        "committerDate": "2026-01-03",
    },
)

Options = dict[str, object]


class VerifyError(Exception):
    pass


def _read_config(root: Path) -> object:
    path = root / CONFIG_PATH
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise VerifyError(f"cannot read {path}: {error}") from error


def _is_plugin(entry: object) -> bool:
    if isinstance(entry, list):
        return bool(entry) and entry[0] == PLUGIN_NAME
    return entry == PLUGIN_NAME


def read_plugin_config(root: Path) -> Options:
    config = _read_config(root)
    plugins = config.get("plugins") if isinstance(config, dict) else None
    entries = plugins if isinstance(plugins, list) else []
    entry = next((item for item in entries if _is_plugin(item)), None)
    if entry is None:
        raise VerifyError(f"{PLUGIN_NAME} is not configured in {CONFIG_PATH}")
    options = entry[1] if isinstance(entry, list) and len(entry) > 1 else {}
    return options if isinstance(options, dict) else {}


def build_context(root: Path) -> Options:
    return {
        "cwd": str(root),
        "options": {
            "repositoryUrl": "https://github.com/gufranco/claude-engineering-rules"
        },
        "lastRelease": {"gitTag": "v0.1.0", "version": "0.1.0"},
        "nextRelease": {"gitTag": "v0.2.0", "version": "0.2.0", "type": "minor"},
        "commits": list(SAMPLE_COMMITS),
    }


def generate_notes(root: Path, options: Options) -> str:
    payload = json.dumps({"pluginConfig": options, "context": build_context(root)})
    command = ["node", "--input-type=module", "--eval", BRIDGE]
    try:
        done = subprocess.run(
            command,
            input=payload,
            capture_output=True,
            text=True,
            cwd=root,
            timeout=NODE_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise VerifyError(f"node did not start: {error}") from error
    if done.returncode != 0:
        detail = done.stderr.strip()
        raise VerifyError(
            f"the release notes generator exited {done.returncode}: {detail}"
        )
    return done.stdout


def assert_rendered(notes: str) -> None:
    if not notes.strip():
        raise VerifyError("the generator produced empty release notes")
    missing = [subject for subject in EXPECTED_SUBJECTS if subject not in notes]
    if missing:
        joined = ", ".join(missing)
        raise VerifyError(f"rendered notes omitted expected commits: {joined}")


def verify(root: Path, args: list[str]) -> str:
    options = read_plugin_config(root)
    notes = generate_notes(root, options)
    assert_rendered(notes)
    preset = options.get("preset", DEFAULT_PRESET)
    report = f'release notes render with preset "{preset}"\n'
    return f"{notes}\n{report}" if PRINT_FLAG in args else report


def main(argv: list[str]) -> int:
    try:
        output = verify(Path.cwd(), argv[1:])
    except VerifyError as error:
        sys.stderr.write(f"verify-release-notes failed: {error}\n")
        return 1
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
