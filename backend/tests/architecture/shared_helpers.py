"""What the shared code already does is not written again in a module: a text that is too long is
cut by `shared.text`, a column that holds JSON is read and written through
`shared.database.json_bytes`, the next number of a list comes from `shared.database.numbering`, a
list is paged by `shared.database.paging`, and the limits of a run are read through
`ExecutionConfig` of the runs."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from architecture.baseline.shared_helpers import (
    HAND_NUMBERING,
    HAND_PAGING,
    JSON_COLUMN_CODECS,
    RUN_LIMIT_READS,
    TEXT_CUTS,
)
from architecture.ratchet import Rule
from architecture.sources import source_files

if TYPE_CHECKING:
    from collections.abc import Callable

TEXT_MODULE = "khoailanggraph.shared.texts.plain_text"
JSON_MODULE = "khoailanggraph.shared.database.json_bytes"
NUMBERING_MODULE = "khoailanggraph.shared.database.numbering"
PAGING_MODULE = "khoailanggraph.shared.database.paging"
# The name of the position where a page starts, as the routes take it.
CURSOR_NAME = "cursor"
EXECUTION_CONFIG_MODULE = "khoailanggraph.modules.runs.domain.execution_config"
# The keys of the config of a run that `ExecutionConfig` reads with their types and defaults.
RUN_LIMIT_KEYS = frozenset({"max_steps", "max_cost_usd"})
# The functions of the numbering module that a caller gives the query of the last number.
NUMBERING_FUNCTIONS = frozenset({"next_number", "insert_numbered"})
JSON_ALIASES = frozenset({"json", "jsonlib"})
# The marks that end a text which was cut.
CUT_MARKS = ("...", "\u2026")
# How the name of a column that holds JSON ends.
JSON_COLUMN_SUFFIX = "_json"


def _has_slice(node: ast.expr) -> bool:
    return any(
        isinstance(part, ast.Subscript) and isinstance(part.slice, ast.Slice)
        for part in ast.walk(node)
    )


def _ends_with_cut_mark(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.strip().endswith(CUT_MARKS)
    )


def text_cuts_in(tree: ast.Module) -> int:
    """How many times a module cuts a text itself: a slice followed by a mark of the cut."""
    return sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.BinOp)
        and isinstance(node.op, ast.Add)
        and _has_slice(node.left)
        and _ends_with_cut_mark(node.right)
    )


def _json_call(node: ast.AST, name: str) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == name
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in JSON_ALIASES
    )


def _names_a_json_column(node: ast.AST) -> bool:
    return any(
        isinstance(part, ast.Attribute) and part.attr.endswith(JSON_COLUMN_SUFFIX)
        for part in ast.walk(node)
    )


def _holds_json_dumps(node: ast.AST) -> bool:
    return any(_json_call(part, "dumps") for part in ast.walk(node))


def json_column_codecs_in(tree: ast.Module) -> int:
    """How many times a module writes JSON to a column, or reads a JSON column, by itself."""
    writes = sum(
        _holds_json_dumps(node.value)
        for node in ast.walk(tree)
        if (
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Attribute) and target.attr.endswith(JSON_COLUMN_SUFFIX)
                for target in node.targets
            )
        )
        or (isinstance(node, ast.keyword) and (node.arg or "").endswith(JSON_COLUMN_SUFFIX))
    )
    reads = sum(
        1 for node in ast.walk(tree) if _json_call(node, "loads") and _names_a_json_column(node)
    )
    return writes + reads


def _calls(function: ast.AST, names: frozenset[str]) -> bool:
    return any(
        isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id in names)
            or (isinstance(node.func, ast.Attribute) and node.func.attr in names)
        )
        for node in ast.walk(function)
    )


def _takes_sql_max(function: ast.AST) -> bool:
    """True for a call of `func.max` of SQLAlchemy, not of the built-in `max`."""
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "max"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "func"
        for node in ast.walk(function)
    )


def _adds_one(function: ast.AST) -> bool:
    return any(
        isinstance(node, ast.BinOp)
        and isinstance(node.op, ast.Add)
        and isinstance(node.right, ast.Constant)
        and node.right.value == 1
        for node in ast.walk(function)
    )


def hand_numbering_in(tree: ast.Module) -> int:
    """How many functions of a module take the largest number of a column and add one, instead of
    giving the query of the last number to the numbering module."""
    return sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and _takes_sql_max(node)
        and _adds_one(node)
        and not _calls(node, NUMBERING_FUNCTIONS)
    )


def _names_the_cursor(node: ast.AST | None) -> bool:
    return node is not None and any(
        (isinstance(part, ast.Name) and part.id == CURSOR_NAME)
        or (isinstance(part, ast.Attribute) and part.attr == CURSOR_NAME)
        for part in ast.walk(node)
    )


def hand_paging_in(tree: ast.Module) -> int:
    """How many times a module cuts a page itself: a query given an `offset`, or a list sliced
    from the cursor."""
    offsets = sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "offset"
    )
    slices = sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.Slice)
        and (_names_the_cursor(node.lower) or _names_the_cursor(node.upper))
    )
    return offsets + slices


def _names_a_run_limit(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value in RUN_LIMIT_KEYS


def run_limit_reads_in(tree: ast.Module) -> int:
    """How many times a module reads a limit of a run from a dict by its key, with `.get` or a
    subscript, instead of reading the typed config."""
    gets = sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and node.args
        and _names_a_run_limit(node.args[0])
    )
    subscripts = sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.Subscript)
        and isinstance(node.ctx, ast.Load)
        and _names_a_run_limit(node.slice)
    )
    return gets + subscripts


def _outside(module: str, count: Callable[[ast.Module], int]) -> dict[str, int]:
    """The count of each module but `module`, for the modules where it is not zero."""
    found = {
        source.name: count(source.tree) for source in source_files() if not source.is_in(module)
    }
    return {name: size for name, size in found.items() if size}


def text_cuts() -> dict[str, int]:
    return _outside(TEXT_MODULE, text_cuts_in)


def json_column_codecs() -> dict[str, int]:
    return _outside(JSON_MODULE, json_column_codecs_in)


def hand_numbering() -> dict[str, int]:
    return _outside(NUMBERING_MODULE, hand_numbering_in)


def hand_paging() -> dict[str, int]:
    return _outside(PAGING_MODULE, hand_paging_in)


def run_limit_reads() -> dict[str, int]:
    return _outside(EXECUTION_CONFIG_MODULE, run_limit_reads_in)


TEXT_RULE = Rule(
    name="a text is cut in one shared place",
    advice="cut the text with truncate or shorten of shared.text",
    baseline_name="TEXT_CUTS",
    find=text_cuts,
    baseline=TEXT_CUTS,
)

JSON_RULE = Rule(
    name="a JSON column is read and written in one shared place",
    advice="read the column with read_object or read_list, and write it with json_bytes",
    baseline_name="JSON_COLUMN_CODECS",
    find=json_column_codecs,
    baseline=JSON_COLUMN_CODECS,
)

NUMBERING_RULE = Rule(
    name="the next number of a list comes from one shared place",
    advice="give the query of the last number to next_number or insert_numbered",
    baseline_name="HAND_NUMBERING",
    find=hand_numbering,
    baseline=HAND_NUMBERING,
)

PAGING_RULE = Rule(
    name="a list is paged in one shared place",
    advice=(
        "page the query with fetch_page, or the list in memory with page_of, of "
        "shared.database.paging"
    ),
    baseline_name="HAND_PAGING",
    find=hand_paging,
    baseline=HAND_PAGING,
)

RUN_LIMITS_RULE = Rule(
    name="the limits of a run are read through its typed config",
    advice="validate the config with ExecutionConfig and read its fields",
    baseline_name="RUN_LIMIT_READS",
    find=run_limit_reads,
    baseline=RUN_LIMIT_READS,
)
