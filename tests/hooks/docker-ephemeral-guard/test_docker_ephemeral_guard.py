from __future__ import annotations

import pytest
from _helpers.hook_assertions import assert_allowed, assert_blocked
from faker import Faker

HOOK = "docker-ephemeral-guard"
fake = Faker()
Faker.seed(4417)
IMAGE = fake.word()
SERVICE = fake.word()


@pytest.mark.parametrize(
    "cmd",
    [
        f"docker run {IMAGE}",
        f"docker container run -it {IMAGE} sh",
        f"docker create {IMAGE}",
        f"docker run -h {SERVICE} {IMAGE}",
        f'cd work && sudo docker run -v "$PWD":/w {IMAGE} make',
        f"FOO=1 command docker run {IMAGE}",
        f"docker compose run {SERVICE} sh",
        f"docker compose -f compose.yml run {SERVICE}",
        f"docker-compose run {SERVICE}",
    ],
)
def test_blocks_a_container_started_without_rm(tool_use, run_hook, cmd):
    # Arrange
    payload = tool_use("Bash", {"command": cmd})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, "without --rm")


@pytest.mark.parametrize(
    "cmd",
    [
        f"docker build -t {IMAGE} .",
        "docker buildx build .",
        f"docker image build -t {IMAGE} .",
        "docker compose build",
        f"docker compose -f compose.yml build {SERVICE}",
        f"docker-compose build {SERVICE}",
    ],
)
def test_blocks_a_build_that_reads_the_layer_cache(tool_use, run_hook, cmd):
    # Arrange
    payload = tool_use("Bash", {"command": cmd})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_blocked(result, "without --no-cache")


@pytest.mark.parametrize(
    "cmd",
    [
        f"docker run --rm {IMAGE}",
        f"docker run --rm=true -it {IMAGE} sh",
        f"docker container create --rm {IMAGE}",
        f"docker compose run --rm {SERVICE}",
        f"docker build --no-cache -t {IMAGE} .",
        "docker buildx build --no-cache .",
        "docker compose build --no-cache",
        "docker run --help",
        "docker ps",
        "docker",
        f'echo "docker run {IMAGE}"',
        "grep 'docker build' Makefile",
        "docker run 'unterminated",
    ],
)
def test_allows_ephemeral_runs_cacheless_builds_and_other_commands(
    tool_use, run_hook, cmd
):
    # Arrange
    payload = tool_use("Bash", {"command": cmd})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)


def test_allows_a_run_without_rm_when_disabled(tool_use, run_hook):
    # Arrange
    payload = tool_use("Bash", {"command": f"docker run {IMAGE}"})

    # Act
    result = run_hook(HOOK, payload, env={"DOCKER_EPHEMERAL_GUARD_DISABLE": "1"})

    # Assert
    assert_allowed(result)


def test_the_minimal_profile_does_not_run_it(tool_use, run_hook):
    # Arrange
    payload = tool_use("Bash", {"command": f"docker run {IMAGE}"})

    # Act
    result = run_hook(HOOK, payload, env={"CLAUDE_HOOK_PROFILE": "minimal"})

    # Assert
    assert_allowed(result)


def test_ignores_tools_other_than_bash(tool_use, run_hook):
    # Arrange
    payload = tool_use(
        "Write", {"file_path": "notes.md", "content": f"docker run {IMAGE}"}
    )

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)
