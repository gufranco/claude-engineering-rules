from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _helpers.raising import raising  # noqa: E402

from _lib import release_runs  # noqa: E402
from _lib.release_runs import run_order  # noqa: E402
from _lib.release_surface import SurfaceAction, SurfaceError, SurfaceKind  # noqa: E402

COMMAND = "GH_TOKEN=$(gh auth token --user someone) gh run rerun 7"


@pytest.mark.parametrize(
    "error", [OSError("absent"), release_runs.subprocess.TimeoutExpired("gh", 1)]
)
def test_a_gh_that_does_not_run_stops_the_check(tmp_path, monkeypatch, error):
    # Arrange
    action = SurfaceAction(SurfaceKind.RERUN, "7", str(tmp_path), "acme/board")
    monkeypatch.setattr(release_runs.subprocess, "run", raising(error))

    # Act
    with pytest.raises(SurfaceError) as raised:
        run_order(action, COMMAND)

    # Assert
    assert str(raised.value) == f"gh did not run: {type(error).__name__}"
