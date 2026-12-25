"""The public functions of the domain take and return typed models, not loose dictionaries."""

from __future__ import annotations

import ast

from architecture.baseline.typed_domain import LOOSE_DICT_SIGNATURES
from architecture.ratchet import Rule, each_once
from architecture.sources import source_files

TYPED_PACKAGE = "khoailanggraph.modules.artifacts.domain"
LOOSE_DICT = "dict[str, Any]"


def loose_dict_signatures() -> set[str]:
    """Public functions of the typed package that take or return `dict[str, Any]`."""
    found = set()
    for source in source_files():
        if not source.is_in(TYPED_PACKAGE):
            continue
        for node in ast.walk(source.tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if node.name.startswith("_"):
                continue
            annotations = [arg.annotation for arg in node.args.args + node.args.kwonlyargs]
            annotations.append(node.returns)
            if any(a is not None and LOOSE_DICT in ast.unparse(a) for a in annotations):
                found.add(f"{source.name}.{node.name}")
    return found


RULE = Rule(
    name="the domain takes and returns typed models",
    advice=f"use a typed model instead of {LOOSE_DICT}",
    baseline_name="LOOSE_DICT_SIGNATURES",
    find=lambda: each_once(loose_dict_signatures()),
    baseline=each_once(LOOSE_DICT_SIGNATURES),
)
