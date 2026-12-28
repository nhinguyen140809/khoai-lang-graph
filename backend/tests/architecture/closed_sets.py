"""A value of a closed set has a named type: an enum, a Literal, or a NewType when the
definition owns the set; never bare `str`."""

from __future__ import annotations

import ast
import re

from architecture.baseline.closed_sets import BARE_STR_FIELDS
from architecture.ratchet import Rule, each_once
from architecture.sources import source_files

# A name that holds a value of a closed set.
CLOSED_SET_NAME = re.compile(
    r"(^|_)(status|kind|role|type|stage|format|intent|direction|code|priority|mode|level)$"
)
BARE_STR = {"str", "str | None", "Mapped[str]", "Mapped[str | None]"}

# The fields whose name says a closed set but whose value is not one, each with the reason.
NOT_CLOSED_SETS: dict[str, str] = {
    "modules.workflow.requirements_graph.step.state.REState.initial_intent": (
        "the words that the user wrote to start the run"
    ),
    "modules.workflow.requirements_graph.step.state.REStateUpdate.initial_intent": (
        "the words that the user wrote to start the run, with the answers they gave about it"
    ),
    "modules.workflow.requirements_graph.step.state.make_initial_state.initial_intent": (
        "the words that the user wrote to start the run"
    ),
    "modules.workflow.requirements_graph.research.corpus_search.task_messages.intent": (
        "the words that the user wrote to start the run"
    ),
    "modules.workflow.requirements_graph.outputs.version_1_outputs.NewPersona.stakeholder_type": (
        "one of the stakeholder types that the elicitation plan of the project lists"
    ),
    "modules.workflow.requirements_graph.nodes.stakeholder_miner_loop.Mining.intent": (
        "the words that the user wrote to start the run"
    ),
    "modules.workflow.requirements_graph.outputs.persona_outputs.PersonaProfile.stakeholder_type": (
        "one of the stakeholder types that the elicitation plan of the project lists"
    ),
    "modules.artifacts.domain.content.items.persona.PersonaContent.stakeholder_type": (
        "one of the stakeholder types that the elicitation plan of the project lists"
    ),
    "modules.exports.infrastructure.api.schemas.ExportBody.format": (
        "a field of a request that a rule checks with a message of its own"
    ),
}


def _annotated_names(tree: ast.Module) -> list[tuple[str, str, ast.expr]]:
    """`(owner, name, annotation)` for every annotated attribute and parameter, the owner
    being the dotted path of the classes and functions around it."""
    found: list[tuple[str, str, ast.expr]] = []

    def visit(node: ast.AST, owner: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, f"{owner}{child.name}.")
            elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                args = child.args
                found.extend(
                    (f"{owner}{child.name}", arg.arg, arg.annotation)
                    for arg in args.posonlyargs + args.args + args.kwonlyargs
                    if arg.annotation is not None
                )
                visit(child, f"{owner}{child.name}.")
            elif isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
                found.append((owner.removesuffix("."), child.target.id, child.annotation))
            else:
                visit(child, owner)

    visit(tree, "")
    return found


def bare_str_fields() -> set[str]:
    """Attributes and parameters named after a closed set that are typed as bare `str`."""
    found = set()
    for source in source_files():
        for owner, name, annotation in _annotated_names(source.tree):
            if CLOSED_SET_NAME.search(name) and ast.unparse(annotation) in BARE_STR:
                where = f"{source.name}.{owner}" if owner else source.name
                found.add(f"{where}.{name}")
    return found


RULE = Rule(
    name="a value of a closed set has a named type",
    advice="type these with an enum, a Literal or a NewType",
    baseline_name="BARE_STR_FIELDS",
    find=lambda: each_once(bare_str_fields() - NOT_CLOSED_SETS.keys()),
    baseline=each_once(BARE_STR_FIELDS),
)
