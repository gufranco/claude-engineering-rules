from __future__ import annotations

from pathlib import Path

TEST_DIR_PARTS = frozenset(
    {
        "tests",
        "test",
        "__tests__",
        "spec",
        "specs",
        "e2e",
        "integration-tests",
    }
)

TEST_NAME_MARKERS = (
    ".test.",
    ".spec.",
    ".int.",
    ".e2e.",
    "_test.",
    "_spec.",
    "Test.",
    "Spec.",
)


HDL_SUFFIXES = frozenset({".v", ".sv", ".vhd", ".vhdl"})


def is_hdl_bench(path: Path) -> bool:
    if path.suffix not in HDL_SUFFIXES:
        return False
    return path.stem.startswith("tb_") or path.stem.endswith(("_tb", ".tb"))


def is_test_file(path: Path) -> bool:
    if is_hdl_bench(path):
        return True
    if set(path.parts) & TEST_DIR_PARTS:
        return True
    return any(marker in path.name for marker in TEST_NAME_MARKERS)
