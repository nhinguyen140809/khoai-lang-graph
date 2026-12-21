"""An interface is named after its role (`ArtifactSink`), without a `Port` suffix or an `I` prefix:
the reader of a signature sees what the parameter does, not how the design names the pattern."""

from __future__ import annotations

import ast

from architecture.ratchet import Rule, each_once
from architecture.sources import source_files

PROTOCOL = "Protocol"
SUFFIX = "Port"
PREFIX = "I"


def base_names(node: ast.ClassDef) -> set[str]:
    """The last part of the name of each base, without its type arguments."""
    return {ast.unparse(base).split("[")[0].split(".")[-1] for base in node.bases}


def interfaces_in(tree: ast.Module) -> list[ast.ClassDef]:
    """The classes of a file that declare an interface."""
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and PROTOCOL in base_names(node)
    ]


def has_pattern_name(name: str) -> bool:
    prefixed = name.startswith(PREFIX) and len(name) > 1 and name[1].isupper()
    return prefixed or name.endswith(SUFFIX)


RULE = Rule(
    name="an interface is named after its role",
    advice="drop the Port suffix or the I prefix of these interfaces",
    find=lambda: each_once(
        f"{source.name}.{node.name}"
        for source in source_files()
        for node in interfaces_in(source.tree)
        if has_pattern_name(node.name)
    ),
)
