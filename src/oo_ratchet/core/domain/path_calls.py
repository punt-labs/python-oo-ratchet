"""File IO done through methods of ``pathlib.Path`` objects."""

from __future__ import annotations

import ast

from .path_types import PathTypes

_METHODS: frozenset[str] = frozenset(
    {
        "read_text",
        "read_bytes",
        "write_text",
        "write_bytes",
        "open",
        "iterdir",
        "glob",
        "rglob",
        "walk",
        "exists",
        "is_file",
        "is_dir",
        "is_symlink",
        "is_junction",
        "is_mount",
        "is_socket",
        "is_fifo",
        "is_block_device",
        "is_char_device",
        "stat",
        "lstat",
        "owner",
        "group",
        "samefile",
        "mkdir",
        "rmdir",
        "unlink",
        "rename",
        "replace",
        "touch",
        "chmod",
        "lchmod",
        "symlink_to",
        "hardlink_to",
        "readlink",
        "resolve",
        "expanduser",
    }
)
_CLASS_METHODS: frozenset[str] = frozenset({"cwd", "home"})


def path_calls(tree: ast.Module) -> list[ast.Call]:
    """Return the file-system calls on path objects in ``tree``, in source order.

    These are the calls in a module that touch the file system through a
    ``Path``. A call counts when its receiver is evidenced to be a ``Path`` (see
    ``PathTypes``, which indexes how ``tree`` names ``pathlib.Path`` and its
    instances) and the method reads, writes, lists or inspects the file
    system, or when it is ``Path.cwd()`` or ``Path.home()``. A method of an
    object with no path evidence never counts, whatever it is called.
    """
    types = PathTypes(tree)
    if not types.has_path_class():
        return []
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _is_io(node, types)
    ]


def _is_io(node: ast.Call, types: PathTypes) -> bool:
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    if types.is_class(func.value):
        return func.attr in _CLASS_METHODS
    return func.attr in _METHODS and types.is_path(func.value)
