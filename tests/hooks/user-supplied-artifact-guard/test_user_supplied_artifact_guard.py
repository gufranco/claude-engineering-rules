from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from _helpers.hook_assertions import assert_allowed, assert_blocked

ROOT = Path(__file__).resolve().parents[3]
HOOK = ROOT / "hooks" / "user-supplied-artifact-guard.py"
sys.path.insert(0, str(ROOT / "hooks"))

from _lib.bypass_writer import set_bypass  # noqa: E402
from _lib.output import validate_block_message  # noqa: E402

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
}


@pytest.fixture()
def git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    subprocess.run(
        ["git", "init", "-q", str(tmp_path)],
        check=True,
        env={**os.environ, **GIT_ENV},
        timeout=30,
    )
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _write(repo: Path, name: str, payload: bytes) -> Path:
    target = repo / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return target


def _stage(repo: Path, name: str, payload: bytes) -> Path:
    target = _write(repo, name, payload)
    subprocess.run(["git", "add", "--", name], check=True, cwd=str(repo), timeout=30)
    return target


def _manifest(repo: Path, payload: bytes, *, label: str = "base-rom") -> None:
    digest = hashlib.sha256(payload).hexdigest()
    body = {
        "version": 1,
        "artifacts": [
            {
                "id": label,
                "accepted": [{"size": len(payload), "sha256": digest}],
            }
        ],
    }
    (repo / "artifacts.manifest.json").write_text(json.dumps(body), encoding="utf-8")


def test_ignores_non_git_command(git_repo: Path, tool_use, run_hook) -> None:
    # Arrange
    _stage(git_repo, "game.gba", b"rom-bytes")
    payload = tool_use("Bash", {"command": "ls -la"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


def test_allows_ordinary_staged_files(git_repo: Path, tool_use, run_hook) -> None:
    # Arrange
    _stage(git_repo, "src/index.ts", b"export const x = 1;\n")
    payload = tool_use("Bash", {"command": "git commit -m 'feat: add x'"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


def test_ignores_markdown_extension(git_repo: Path, tool_use, run_hook) -> None:
    # Arrange
    _stage(git_repo, "docs/guide.md", b"# Guide\n")
    payload = tool_use("Bash", {"command": "git commit -m 'docs: add guide'"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


def test_blocks_commit_of_artifact_extension(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    _stage(git_repo, "roms/game.gba", b"rom-bytes")
    payload = tool_use("Bash", {"command": "git commit -m 'chore: add rom'"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_blocked(result, "roms/game.gba")
    assert "user-supplied-artifact-guard" in stderr


def test_blocks_commit_when_digest_matches_manifest(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    body = b"the-exact-artifact-bytes"
    _manifest(git_repo, body)
    _stage(
        git_repo,
        "artifacts.manifest.json",
        (git_repo / "artifacts.manifest.json").read_bytes(),
    )
    _stage(git_repo, "assets/blob.dat", body)
    payload = tool_use("Bash", {"command": "git commit -m 'chore: assets'"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_blocked(result, "assets/blob.dat")
    assert "manifest" in stderr


def test_allows_commit_when_manifest_has_no_match(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    _manifest(git_repo, b"the-exact-artifact-bytes")
    _stage(git_repo, "notes.txt", b"unrelated content of a different length")
    payload = tool_use("Bash", {"command": "git commit -m 'docs: notes'"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


def test_allows_same_size_but_different_content(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    body = b"the-exact-artifact-bytes"
    _manifest(git_repo, body)
    _stage(git_repo, "notes.txt", b"x" * len(body))
    payload = tool_use("Bash", {"command": "git commit -m 'docs: notes'"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


def test_blocks_explicit_git_add_of_artifact(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    _write(git_repo, "game.sfc", b"rom-bytes")
    payload = tool_use("Bash", {"command": "git add game.sfc"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, "game.sfc")


def test_allows_git_add_of_ordinary_file(git_repo: Path, tool_use, run_hook) -> None:
    # Arrange
    _write(git_repo, "README.md", b"# Title\n")
    payload = tool_use("Bash", {"command": "git add README.md"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


def test_block_message_follows_canonical_schema(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    _stage(git_repo, "bios/scph1001.bin", b"bios-bytes")
    _stage(git_repo, "game.nds", b"rom-bytes")
    payload = tool_use("Bash", {"command": "git commit -m 'chore: add'"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    _code, stderr = assert_blocked(
        result,
        "BLOCKED by user-supplied-artifact-guard (standards/artifact-identity.md (Never Become a",
    )
    assert validate_block_message(stderr) == []


def test_env_bypass_allows(git_repo: Path, tool_use, run_hook) -> None:
    # Arrange
    _stage(git_repo, "game.gba", b"rom-bytes")
    payload = tool_use("Bash", {"command": "git commit -m 'chore: add rom'"})

    # Act
    result = run_hook(HOOK, payload, env={"USER_SUPPLIED_ARTIFACT_DISABLE": "1"})

    # Assert
    assert_allowed(result)


def test_registry_bypass_allows(
    git_repo: Path, tmp_path: Path, tool_use, run_hook
) -> None:
    # Arrange
    _stage(git_repo, "game.gba", b"rom-bytes")
    registry = tmp_path / "bypass.json"
    set_bypass(
        "user-supplied-artifact-guard",
        ttl_seconds=600,
        reason="test",
        state_path=registry,
    )
    payload = tool_use("Bash", {"command": "git commit -m 'chore: add rom'"})

    # Act
    result = run_hook(HOOK, payload, env={"CLAUDE_BYPASS_STATE": str(registry)})

    # Assert
    assert_allowed(result)


def test_blocks_a_memory_image_that_decodes_to_a_vendor_notice(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    words = b"Copyright ACME ENTERPRISES,LTD. 1994".hex(" ", 2)
    _stage(git_repo, "ram/boot.mem", f"@00000000 {words}\n".encode())
    payload = tool_use("Bash", {"command": "git commit -m x"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, "decodes to a copyright notice: Copyright ACME")


def test_allows_a_memory_image_of_plain_data(
    git_repo: Path, tool_use, run_hook
) -> None:
    # Arrange
    _stage(git_repo, "ram/sine.mem", b"@0 00 18 30 47 5A 6A\n")
    payload = tool_use("Bash", {"command": "git commit -m x"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)
