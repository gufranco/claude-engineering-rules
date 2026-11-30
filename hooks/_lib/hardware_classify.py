from __future__ import annotations

import os
from collections.abc import Callable
from typing import Final

from _lib.hardware_tools import (
    ARTIFACT_WRITERS,
    EFINITY_FLOW_FLAGS,
    EFINITY_PROGRAM_FLOW,
    ESPTOOL_ERASE_ALL,
    ESPTOOL_VERBS,
    FPGA_LOADER_ERASE,
    FPGA_LOADER_PASSIVE,
    FUSE_MEMORY_WRITE,
    FUSE_WRITE,
    GENERIC_ERASE,
    GENERIC_PROGRAMMERS,
    HELP_FLAGS,
    IDF_BUILD_FUSE_TARGETS,
    IDF_CONTACTS,
    IDF_FUSE_WRITE,
    IDF_WRITES,
    NAKED_VERBS,
    OPENOCD_ERASE,
    OPENOCD_WRITE,
    PARTITION_WRITES,
    ActionKind,
)

SEVERITY: Final = (
    ActionKind.PASSIVE,
    ActionKind.CONTACT,
    ActionKind.WRITE,
    ActionKind.FORBIDDEN,
)


def _verb(word: str) -> str:
    return word.replace("_", "-")


def worst(kinds: list[ActionKind]) -> ActionKind:
    return max(kinds, key=SEVERITY.index, default=ActionKind.PASSIVE)


def _positional(args: tuple[str, ...]) -> list[str]:
    return [_verb(arg) for arg in args if not arg.startswith("-")]


def _esptool(args: tuple[str, ...]) -> ActionKind:
    words = _positional(args)
    known = next((word for word in words if word in ESPTOOL_VERBS), "")
    if not known:
        return ActionKind.CONTACT if words else ActionKind.PASSIVE
    if known == "write-flash" and ESPTOOL_ERASE_ALL & set(args):
        return ActionKind.FORBIDDEN
    return ESPTOOL_VERBS[known]


def _espefuse(args: tuple[str, ...]) -> ActionKind:
    if "--virt" in args or not args:
        return ActionKind.PASSIVE
    if any(FUSE_WRITE.fullmatch(word) for word in _positional(args)):
        return ActionKind.FORBIDDEN
    return ActionKind.CONTACT


def _idf_verb(word: str) -> ActionKind:
    if word == "erase-flash" or IDF_FUSE_WRITE.fullmatch(word):
        return ActionKind.FORBIDDEN
    if word in IDF_WRITES:
        return ActionKind.WRITE
    reads_fuses = word.startswith("efuse-") and word not in IDF_BUILD_FUSE_TARGETS
    if word in IDF_CONTACTS or reads_fuses:
        return ActionKind.CONTACT
    return ActionKind.PASSIVE


def _idf(args: tuple[str, ...]) -> ActionKind:
    return worst([_idf_verb(word) for word in _positional(args)])


def _partition_tool(args: tuple[str, ...]) -> ActionKind:
    if not args:
        return ActionKind.PASSIVE
    writes = PARTITION_WRITES & set(_positional(args))
    return ActionKind.WRITE if writes else ActionKind.CONTACT


def _fpga_loader(args: tuple[str, ...]) -> ActionKind:
    if FPGA_LOADER_ERASE in args:
        return ActionKind.FORBIDDEN
    if not args or FPGA_LOADER_PASSIVE & set(args):
        return ActionKind.PASSIVE
    return ActionKind.WRITE if _positional(args) else ActionKind.CONTACT


def _efinity(args: tuple[str, ...]) -> ActionKind:
    flows = [
        value
        for flag, value in zip(args, args[1:], strict=False)
        if flag in EFINITY_FLOW_FLAGS
    ]
    inline = [arg.split("=", 1)[1] for arg in args if arg.startswith("--flow=")]
    programs = EFINITY_PROGRAM_FLOW in (*flows, *inline)
    return ActionKind.WRITE if programs else ActionKind.PASSIVE


def _openocd(args: tuple[str, ...]) -> ActionKind:
    text = " ".join(args)
    if OPENOCD_ERASE.search(text):
        return ActionKind.FORBIDDEN
    if OPENOCD_WRITE.search(text):
        return ActionKind.WRITE
    return ActionKind.CONTACT if args else ActionKind.PASSIVE


def _generic(args: tuple[str, ...]) -> ActionKind:
    if not args:
        return ActionKind.PASSIVE
    if any(GENERIC_ERASE.fullmatch(a) or FUSE_MEMORY_WRITE.fullmatch(a) for a in args):
        return ActionKind.FORBIDDEN
    return ActionKind.CONTACT


def _image_writer(args: tuple[str, ...]) -> ActionKind:
    generic = _generic(args)
    writes = generic is ActionKind.CONTACT and bool(_positional(args))
    return ActionKind.WRITE if writes else generic


CLASSIFIERS: Final[dict[str, Callable[[tuple[str, ...]], ActionKind]]] = {
    "esptool": _esptool,
    "espefuse": _espefuse,
    "idf": _idf,
    "parttool": _partition_tool,
    "otatool": _partition_tool,
    "openFPGALoader": _fpga_loader,
    "openfpgaloader": _fpga_loader,
    "efx_run": _efinity,
    "openocd": _openocd,
    **{name: _generic for name in GENERIC_PROGRAMMERS},
    **{name: _image_writer for name in ARTIFACT_WRITERS},
}


def _tool_name(word: str) -> str:
    return os.path.basename(word).removesuffix(".py").removesuffix(".exe")


def tool_use(
    words: tuple[str, ...],
) -> tuple[str, ActionKind, tuple[str, ...]] | None:
    for index, word in enumerate(words):
        name = _tool_name(word)
        if name in CLASSIFIERS:
            args = words[index + 1 :]
            helped = bool(HELP_FLAGS & set(args))
            kind = ActionKind.PASSIVE if helped else CLASSIFIERS[name](args)
            return name, kind, args
    kinds = [NAKED_VERBS[verb] for w in words[1:] if (verb := _verb(w)) in NAKED_VERBS]
    return (words[0], worst(kinds), words[1:]) if kinds else None
