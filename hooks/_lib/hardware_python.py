from __future__ import annotations

import ast
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Final

UNKNOWN: Final = "SUBST"
MAX_RESOLUTION_DEPTH: Final = 4
TOOL_MODULES: Final = frozenset({"esptool", "espefuse"})
DEVICE_MODULES: Final = frozenset({"pyftdi", "usb"})
SERIAL_MODULE: Final = "serial"
SERIAL_OPENERS: Final = frozenset({"Serial", "serial_for_url"})
DYNAMIC_IMPORTS: Final = frozenset(
    {"__import__", "import_module", "run_module", "run_path"}
)
PROCESS_MODULES: Final = frozenset(
    {"subprocess", "os", "pty", "asyncio", "pexpect", "sh", "shutil", "commands"}
)
PROCESS_CALLS: Final = frozenset(
    {
        "Popen",
        "call",
        "check_call",
        "check_output",
        "create_subprocess_exec",
        "create_subprocess_shell",
        "execl",
        "execle",
        "execlp",
        "execv",
        "execve",
        "execvp",
        "getoutput",
        "getstatusoutput",
        "popen",
        "posix_spawn",
        "run",
        "spawn",
        "spawnl",
        "spawnlp",
        "spawnv",
        "spawnvp",
        "system",
    }
)


@dataclass(frozen=True, slots=True)
class PythonUse:
    argvs: tuple[tuple[str, ...], ...]
    shells: tuple[str, ...]
    imports: tuple[str, ...]
    opens_device: bool


@dataclass(frozen=True, slots=True)
class _Module:
    tree: ast.Module
    names: Mapping[str, str]
    values: Mapping[str, tuple[ast.expr, ...]]


def _imported_names(tree: ast.Module) -> dict[str, str]:
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                key = item.asname or item.name.split(".", 1)[0]
                origin = item.name if item.asname else key
                names = {**names, key: origin}
        if isinstance(node, ast.ImportFrom) and node.module:
            found = {
                item.asname or item.name: f"{node.module}.{item.name}"
                for item in node.names
            }
            names = {**names, **found}
    return names


def _assigned_values(tree: ast.Module) -> dict[str, tuple[ast.expr, ...]]:
    values: dict[str, tuple[ast.expr, ...]] = {}
    for node in ast.walk(tree):
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        if isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        value = getattr(node, "value", None)
        for target in targets:
            if isinstance(target, ast.Name) and isinstance(value, ast.expr):
                values = {**values, target.id: (*values.get(target.id, ()), value)}
    return values


def _dotted(node: ast.expr, names: Mapping[str, str]) -> str:
    if isinstance(node, ast.Name):
        return names.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value, names)}.{node.attr}"
    return ""


def _joined(node: ast.JoinedStr) -> str:
    return "".join(
        part.value
        if isinstance(part, ast.Constant) and isinstance(part.value, str)
        else UNKNOWN
        for part in node.values
    )


def _words(node: ast.expr, module: _Module, depth: int = 0) -> tuple[str, ...]:
    if depth > MAX_RESOLUTION_DEPTH:
        return (UNKNOWN,)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, ast.JoinedStr):
        return (_joined(node),)
    if isinstance(node, (ast.List, ast.Tuple)):
        return tuple(w for item in node.elts for w in _words(item, module, depth + 1))
    if isinstance(node, ast.Starred):
        return _words(node.value, module, depth + 1)
    if isinstance(node, ast.BinOp):
        return _added(node, module, depth)
    if isinstance(node, ast.Name) and node.id in module.values:
        found = module.values[node.id]
        return tuple(w for value in found for w in _words(value, module, depth + 1))
    if isinstance(node, ast.Call):
        return tuple(w for arg in node.args for w in _words(arg, module, depth + 1))
    return (UNKNOWN,)


def _added(node: ast.BinOp, module: _Module, depth: int) -> tuple[str, ...]:
    left = _words(node.left, module, depth + 1)
    right = _words(node.right, module, depth + 1)
    texts = isinstance(node.left, (ast.Constant, ast.JoinedStr, ast.BinOp))
    if texts and len(left) == len(right) == 1:
        return (left[0] + right[0],)
    return (*left, *right)


def _call_words(call: ast.Call, module: _Module) -> tuple[str, ...]:
    return tuple(word for arg in call.args for word in _words(arg, module))


def _library_argv(call: ast.Call, origin: str, module: _Module) -> tuple[str, ...]:
    tool, function = origin.split(".", 1)[0], origin.rsplit(".", 1)[-1]
    words = _call_words(call, module) or (UNKNOWN,)
    return (tool, *words) if function == "main" else (tool, function, *words)


def _dynamic_tool(call: ast.Call, name: str) -> tuple[str, ...]:
    first = call.args[0] if call.args else None
    value = first.value if isinstance(first, ast.Constant) else None
    if name not in DYNAMIC_IMPORTS or not isinstance(value, str):
        return ()
    tool = value.split(".", 1)[0]
    return (tool, UNKNOWN) if tool in TOOL_MODULES else ()


def _opens(origin: str) -> bool:
    root, last = origin.split(".", 1)[0], origin.rsplit(".", 1)[-1]
    return root in DEVICE_MODULES or (root == SERIAL_MODULE and last in SERIAL_OPENERS)


def _calls(module: _Module) -> Iterator[tuple[ast.Call, str]]:
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Call):
            yield node, _dotted(node.func, module.names)


def _list_literals(module: _Module) -> Iterator[tuple[str, ...]]:
    for node in ast.walk(module.tree):
        if isinstance(node, (ast.List, ast.Tuple)):
            yield _words(node, module)


def _starts_processes(module: _Module) -> bool:
    roots = {origin.split(".", 1)[0] for origin in module.names.values()}
    return bool(roots & PROCESS_MODULES)


def python_use(text: str, direct_only: bool) -> PythonUse:
    tree = ast.parse(text)
    module = _Module(tree, _imported_names(tree), _assigned_values(tree))
    argvs: list[tuple[str, ...]] = []
    shells: list[str] = []
    opens = False
    for call, origin in _calls(module):
        last = origin.rsplit(".", 1)[-1]
        if origin.split(".", 1)[0] in TOOL_MODULES and "." in origin:
            argvs = [*argvs, _library_argv(call, origin, module)]
        argvs = [*argvs, *filter(None, [_dynamic_tool(call, last)])]
        opens = opens or _opens(origin)
        if last in PROCESS_CALLS and "." in origin:
            words = _call_words(call, module)
            argvs = [*argvs, words]
            shells = [*shells, *(word for word in words if " " in word)]
    if _starts_processes(module) and not direct_only:
        argvs = [*argvs, *_list_literals(module)]
    imports = () if direct_only else tuple(module.names.values())
    return PythonUse(tuple(argvs), tuple(shells), imports, opens)
