"""The name of an implementation ends with its interface, so that a reader sees what it is: the last
word of the interface is enough (`FallbackSearch` is a `DocumentSearch`). A class that wraps an
implementation ends with `Decorator` instead, and the facade of a module, which passes some of its
operations on, ends with `Facade`."""

from __future__ import annotations

import ast
import re

from architecture.ratchet import Rule, each_once
from architecture.sources import source_files

LAST_WORD = re.compile(r"[A-Z][a-z0-9]*$")
DECORATOR = "Decorator"
FACADE = "Facade"


def _bases(node: ast.ClassDef) -> set[str]:
    return {ast.unparse(base).split("[")[0].split(".")[-1] for base in node.bases}


def _methods(node: ast.ClassDef) -> set[str]:
    return {
        item.name
        for item in node.body
        if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef)
        and not item.name.startswith("_")
    }


def _attributes(node: ast.ClassDef) -> set[str]:
    """The public attributes that the class declares or that its methods set on `self`."""
    names = {
        item.target.id
        for item in node.body
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
    }
    for item in ast.walk(node):
        targets = (
            item.targets
            if isinstance(item, ast.Assign)
            else [item.target]
            if isinstance(item, ast.AnnAssign)
            else []
        )
        names |= {
            target.attr
            for target in targets
            if isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name)
            and target.value.id == "self"
        }
    return {name for name in names if not name.startswith("_")}


def _last_word(name: str) -> str:
    found = LAST_WORD.search(name)
    return found.group() if found else name


def misnamed_in(trees: dict[str, ast.Module]) -> set[str]:
    """`class -> interface` for each implementation with another name. A class implements an
    interface when it names it as a base, or has all its public methods, and its attributes too. An
    interface of attributes only is a shape of data, and leaves the names free."""
    classes = [
        (module, node)
        for module, tree in trees.items()
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
    ]
    interfaces = {
        node.name: (_methods(node), _attributes(node))
        for _, node in classes
        if "Protocol" in _bases(node)
    }
    found = set()
    for module, node in classes:
        if node.name in interfaces:
            continue
        mine = {
            name
            for name, (methods, fields) in interfaces.items()
            if name in _bases(node)
            or (methods and methods <= _methods(node) and fields <= _attributes(node))
        }
        endings = {DECORATOR, FACADE, *(_last_word(name) for name in mine)}
        # Two interfaces may ask for the same methods; the name of one of them is enough.
        if mine and not node.name.endswith(tuple(endings)):
            found.add(f"{module}.{node.name} -> {', '.join(sorted(mine))}")
    return found


RULE = Rule(
    name="an implementation is named after its interface",
    advice="end these names with the interface that the class implements",
    find=lambda: each_once(misnamed_in({source.name: source.tree for source in source_files()})),
)
