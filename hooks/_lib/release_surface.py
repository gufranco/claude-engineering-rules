from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Final

from _lib.shell_expansion import SimpleCommand, expanded_commands

GIT_TIMEOUT_SECONDS: Final = 5
POLICY_FILES: Final = ("AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md")
WORKFLOW_FOLDER: Final = ".github/workflows"
WORKFLOW_SUFFIXES: Final = (".yml", ".yaml")
MUTATING_METHODS: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})
BODY_FLAGS: Final = frozenset({"-f", "-F", "--field", "--raw-field", "--input"})
VALUE_FLAGS: Final = frozenset(
    {
        "-R",
        "--repo",
        "-b",
        "--body",
        "-e",
        "--env",
        "-o",
        "--org",
        "-X",
        "--method",
        "-r",
        "--ref",
        "-a",
        "--app",
        "-v",
        "--visibility",
        "-j",
        "--job",
        *BODY_FLAGS,
    }
)
RELEASE_NAME: Final = re.compile(
    r"SIGN|OTA|PUBLISH|RELEASE|DEPLOY|FTP|ROLLOUT|CHANNEL", re.IGNORECASE
)
RELEASE_STEP: Final = re.compile(
    r"gh release|action-gh-release|semantic-release|npm publish|pnpm publish"
    r"|twine upload|gh-action-pypi-publish|docker push|push: true|ftp|\bdeploy"
    r"|\bsign(?:ing|ed)?[-_ ]",
    re.IGNORECASE,
)
CONFIG_REFERENCE: Final = re.compile(r"\b(?:secrets|vars)\.(\w+)")
CONFIG_VERBS: Final = frozenset({"set", "delete", "remove"})
API_CONFIG: Final = re.compile(r"/(?:secrets|variables)/([\w-]+)$")
API_DISPATCH: Final = re.compile(r"/dispatches$")
API_WORKFLOW: Final = re.compile(r"/actions/workflows/([^/]+)/dispatches$")
API_RERUN: Final = re.compile(r"^/?repos/([^/]+/[^/]+)/actions/runs/(\d+)/rerun")
API_REFS: Final = re.compile(r"/git/refs(?:/tags|$)")
TAG_NAME: Final = re.compile(r"v?\d+\.\d+(?:\.\d+)?\S*")
TAG_PUSH_FLAGS: Final = frozenset({"--tags", "--follow-tags", "--mirror"})
PROHIBITION: Final = re.compile(
    r"\b(?:do not|don't|never|must not|may not)\b", re.IGNORECASE
)
TAG_WORD: Final = re.compile(r"\btags?\b", re.IGNORECASE)
VERSION_WORD: Final = re.compile(r"release|version|semver|vMAJOR|\bv\d", re.IGNORECASE)
STATEMENT_BREAK: Final = re.compile(r"\n\s*\n|\n\s*(?:[-*]|\d+\.)\s|(?<=[.!?])\s+")


class SurfaceKind(str, Enum):
    CONFIG = "config"
    TAG = "tag"
    DISPATCH = "dispatch"
    RERUN = "rerun"


class SurfaceError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class SurfaceAction:
    kind: SurfaceKind
    detail: str
    cwd: str
    repo: str = ""


def _positional(args: tuple[str, ...]) -> list[str]:
    pairs = zip(("", *args), args, strict=False)
    return [
        arg
        for previous, arg in pairs
        if not arg.startswith("-") and previous not in VALUE_FLAGS
    ]


def _first(args: tuple[str, ...]) -> str:
    return next(iter(_positional(args)), "")


def _option(args: tuple[str, ...], *names: str) -> str:
    pairs = zip(args, args[1:], strict=False)
    return next((value for flag, value in pairs if flag in names), "")


def _git(cwd: str, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", cwd, *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def repository_root(cwd: str) -> Path | None:
    top = _git(cwd, "rev-parse", "--show-toplevel")
    return Path(top) if top else None


def origin_repository(cwd: str) -> str:
    url = _git(cwd, "remote", "get-url", "origin") or ""
    match = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/?$", url)
    return match.group(1) if match else ""


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise SurfaceError(f"{path.name} could not be read: {error}") from error


def workflow_text(root: Path | None, name: str) -> str | None:
    stem = os.path.basename(name.split("@", 1)[0])
    folder = (root or Path()) / WORKFLOW_FOLDER
    names = (stem, *(f"{stem}{suffix}" for suffix in WORKFLOW_SUFFIXES))
    found = (folder / candidate for candidate in names)
    path = next((candidate for candidate in found if candidate.is_file()), None)
    return _read(path) if path else None


def publishes(root: Path | None, workflow: str) -> bool:
    text = workflow_text(root, workflow)
    return text is None or RELEASE_STEP.search(text) is not None


def _release_settings(root: Path | None) -> frozenset[str]:
    folder = (root or Path()) / WORKFLOW_FOLDER
    files = [path for path in sorted(folder.glob("*.y*ml")) if path.is_file()]
    texts = [text for path in files if RELEASE_STEP.search(text := _read(path))]
    return frozenset(name for text in texts for name in CONFIG_REFERENCE.findall(text))


def _affects_release(name: str, cwd: str) -> bool:
    if not name or RELEASE_NAME.search(name):
        return True
    return name in _release_settings(repository_root(cwd))


def _forbids_tags(statement: str) -> bool:
    patterns = (PROHIBITION, TAG_WORD, VERSION_WORD)
    return all(pattern.search(statement) for pattern in patterns)


def forbidding_policy(cwd: str) -> str:
    root = repository_root(cwd)
    if root is None:
        return ""
    for name in POLICY_FILES:
        path = root / name
        statements = STATEMENT_BREAK.split(_read(path)) if path.is_file() else []
        if any(_forbids_tags(statement) for statement in statements):
            return name
    return ""


def _method(args: tuple[str, ...]) -> str:
    explicit = _option(args, "-X", "--method").upper()
    return explicit or ("POST" if BODY_FLAGS & set(args) else "GET")


def _api_action(args: tuple[str, ...], cwd: str) -> SurfaceAction | None:
    endpoint = _first(args)
    if _method(args) not in MUTATING_METHODS:
        return None
    rerun = API_RERUN.search(endpoint)
    if rerun:
        return SurfaceAction(SurfaceKind.RERUN, rerun.group(2), cwd, rerun.group(1))
    setting = API_CONFIG.search(endpoint)
    if setting and _affects_release(setting.group(1), cwd):
        return SurfaceAction(SurfaceKind.CONFIG, setting.group(1), cwd)
    workflow = API_WORKFLOW.search(endpoint)
    if API_DISPATCH.search(endpoint):
        return _dispatch(workflow.group(1) if workflow else "", cwd)
    if API_REFS.search(endpoint) and "tags" in " ".join(args):
        return SurfaceAction(SurfaceKind.TAG, endpoint, cwd)
    return None


def _dispatch(workflow: str, cwd: str) -> SurfaceAction | None:
    if workflow and not publishes(repository_root(cwd), workflow):
        return None
    return SurfaceAction(SurfaceKind.DISPATCH, workflow or "unnamed", cwd)


def _config_action(args: tuple[str, ...], cwd: str) -> SurfaceAction | None:
    if not args or args[0] not in CONFIG_VERBS:
        return None
    name = _first(args[1:])
    if not _affects_release(name, cwd):
        return None
    return SurfaceAction(SurfaceKind.CONFIG, name or "a file of settings", cwd)


def _gh_action(args: tuple[str, ...], cwd: str) -> SurfaceAction | None:
    area, verb = (*args, "", "")[:2]
    if area == "api":
        return _api_action(args[1:], cwd)
    if area in ("variable", "secret"):
        return _config_action(args[1:], cwd)
    target = _first(args[2:])
    if (area, verb) == ("workflow", "run"):
        return _dispatch(target, cwd)
    if (area, verb) == ("run", "rerun"):
        repo = _option(args, "-R", "--repo")
        return SurfaceAction(SurfaceKind.RERUN, target, cwd, repo)
    if area == "release" and verb in ("create", "delete"):
        return SurfaceAction(SurfaceKind.TAG, target, cwd)
    return None


def _names_a_tag(refspec: str, cwd: str) -> bool:
    target = refspec.lstrip("+").rsplit(":", 1)[-1]
    if target.startswith("refs/tags/") or TAG_NAME.fullmatch(target):
        return True
    return _git(cwd, "rev-parse", "-q", "--verify", f"refs/tags/{target}") is not None


def _git_action(args: tuple[str, ...], cwd: str) -> SurfaceAction | None:
    if "push" not in args:
        return None
    position = args.index("push")
    directory = os.path.join(cwd, _option(args[:position], "-C"))
    words = args[position + 1 :]
    refspecs = [word for word in words if not word.startswith("-")][1:]
    tagged = [spec for spec in refspecs if _names_a_tag(spec, directory)]
    named = (*sorted(TAG_PUSH_FLAGS & set(words)), *tagged)
    if not named:
        return None
    return SurfaceAction(SurfaceKind.TAG, " ".join(named), directory)


def _command_action(command: SimpleCommand) -> SurfaceAction | None:
    for index, word in enumerate(command.words):
        name = os.path.basename(word)
        if name == "gh":
            return _gh_action(command.words[index + 1 :], command.cwd)
        if name == "git":
            return _git_action(command.words[index + 1 :], command.cwd)
    return None


def surface_actions(command: str, cwd: str) -> tuple[SurfaceAction, ...]:
    found = (_command_action(simple) for simple in expanded_commands(command, cwd))
    return tuple(action for action in found if action is not None)
