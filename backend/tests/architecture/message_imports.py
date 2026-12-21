"""The messages of a part are read through its module (`messages.RUN_NOT_FOUND`), so that a file
says where each message comes from and does not list every message it uses in its imports."""

from __future__ import annotations

import ast

from architecture.ratchet import Rule, each_once
from architecture.sources import PACKAGE, short, source_files

MESSAGES = "messages"


def message_imports_in(tree: ast.Module) -> set[str]:
    """The message modules of the package that a file takes single names from."""
    return {
        short(node.module)
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module is not None
        and node.module.startswith(f"{PACKAGE}.")
        and node.module.rsplit(".", 1)[-1] == MESSAGES
    }


RULE = Rule(
    name="messages are read through their module",
    advice="import the messages module and write `messages.NAME`",
    find=lambda: each_once(
        f"{source.name} -> {module}"
        for source in source_files()
        for module in message_imports_in(source.tree)
    ),
)
