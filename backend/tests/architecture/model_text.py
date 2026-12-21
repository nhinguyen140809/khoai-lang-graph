"""What a model is told is in a versioned prompt file, not in the code.

The rule reads the messages that the code builds and follows a text to the local variable or the
constant that holds it, also a constant of another module. It does not see a text that another
function returns, nor the descriptions of the fields of an answer, which belong to its schema.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from architecture.baseline.model_text import MODEL_TEXTS
from architecture.ratchet import Rule, each_once
from architecture.sources import source_files

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from architecture.sources import SourceFile

MESSAGE_CLASSES = {"SystemMessage", "HumanMessage"}
MESSAGE_ROLES = {"system", "human"}
MESSAGE_PAIR = 2
# Tags and placeholders only mark where data goes.
MARKUP = re.compile(r"<[^>]*>|\{[^}]*\}")
WORD = re.compile(r"[A-Za-z]{2,}")
# Fewer words label a piece of data; more tell the model something.
LABEL_WORDS = 2

type Texts = Mapping[str, list[ast.expr]]


@dataclass(frozen=True)
class Constant:
    """A constant that a module can name: where it is written, and what it holds."""

    place: str
    values: list[ast.expr]


def _message_text(node: ast.AST) -> ast.expr | None:
    """The text of a message that `node` builds: `HumanMessage(text)` or `("human", text)`."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id in MESSAGE_CLASSES:
            named = [keyword.value for keyword in node.keywords if keyword.arg == "content"]
            return next(iter([*node.args, *named]), None)
    elif isinstance(node, ast.Tuple) and len(node.elts) == MESSAGE_PAIR:
        role, text = node.elts
        if isinstance(role, ast.Constant) and role.value in MESSAGE_ROLES:
            return text
    return None


def _assigned(body: ast.AST, *, deep: bool) -> dict[str, list[ast.expr]]:
    """What each name is given in `body`, `+=` included."""
    found: dict[str, list[ast.expr]] = {}
    for node in ast.walk(body) if deep else ast.iter_child_nodes(body):
        if isinstance(node, ast.Assign):
            targets: list[ast.expr] = node.targets
        elif isinstance(node, ast.AnnAssign | ast.AugAssign):
            targets = [node.target]
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name) and node.value is not None:
                found.setdefault(target.id, []).append(node.value)
    return found


def _tells(expression: ast.expr) -> bool:
    """Whether a string written in the expression says something to the model."""
    return any(
        len(WORD.findall(MARKUP.sub(" ", _written(node)))) > LABEL_WORDS
        for node in ast.walk(expression)
    )


def _written(node: ast.AST) -> str:
    """The text of a string in the code; for an f-string, its fixed parts together."""
    if isinstance(node, ast.JoinedStr):
        return " ".join(_written(part) for part in node.values)
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def constants_of(sources: Iterable[SourceFile]) -> dict[str, dict[str, Constant]]:
    """The constants that each module can name: its own, and those it imports from another."""
    files = list(sources)
    own = {
        source.module: {
            name: Constant(f"{source.name}.{name}", values)
            for name, values in _assigned(source.tree, deep=False).items()
        }
        for source in files
    }
    return {
        source.module: {**_imported(source.tree, own), **own[source.module]} for source in files
    }


def _imported(tree: ast.Module, own: Mapping[str, Mapping[str, Constant]]) -> dict[str, Constant]:
    return {
        alias.asname or alias.name: constant
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
        for alias in node.names
        if (constant := own.get(node.module, {}).get(alias.name)) is not None
    }


def _places(
    text: ast.expr, owner: str, local: Texts, constants: Mapping[str, Constant]
) -> Iterator[str]:
    """Where the words of a message are written: a constant, or the function around it."""
    waiting, seen = [text], set[str]()
    while waiting:
        expression = waiting.pop()
        if _tells(expression):
            yield owner
        for node in ast.walk(expression):
            if not isinstance(node, ast.Name) or node.id in seen:
                continue
            seen.add(node.id)
            if node.id in local:
                waiting.extend(local[node.id])
            elif (constant := constants.get(node.id)) and any(map(_tells, constant.values)):
                yield constant.place


def model_texts_in(sources: Iterable[SourceFile]) -> set[str]:
    """The constants and functions that hold words for a model."""
    files = list(sources)
    constants = constants_of(files)
    return {
        place
        for source in files
        for function in ast.walk(source.tree)
        if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef)
        for node in ast.walk(function)
        if (text := _message_text(node)) is not None
        for place in _places(
            text,
            f"{source.name}.{function.name}",
            _assigned(function, deep=True),
            constants[source.module],
        )
    }


RULE = Rule(
    name="what a model is told is in a prompt file",
    advice="move these words to a versioned prompt file",
    baseline_name="MODEL_TEXTS",
    find=lambda: each_once(model_texts_in(source_files())),
    baseline=each_once(MODEL_TEXTS),
)
