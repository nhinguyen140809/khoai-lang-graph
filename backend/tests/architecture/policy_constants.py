"""A limit that decides how an agent works is in the workflow definition or the settings, where a
run records it, and not a number in the code of the agent."""

from __future__ import annotations

import ast
import re

from architecture.baseline.policy_constants import POLICY_CONSTANTS
from architecture.ratchet import Rule, each_once
from architecture.sources import SourceFile, source_files

# The code of the agents: those of the workflow, and the assistant.
AGENT_PACKAGES = (
    "khoailanggraph.modules.workflow",
    "khoailanggraph.modules.assistant.infrastructure",
)
POLICY_NAME = re.compile(r"^_?(MAX_\w+|HISTORY_\w+|\w+_(LIMIT|TAIL))$")


def in_agent_code(source: SourceFile) -> bool:
    return any(source.is_in(package) for package in AGENT_PACKAGES)


def _is_number(value: ast.expr | None) -> bool:
    """True for a number written in the code; a value read from the definition is none."""
    if value is None or any(isinstance(node, ast.Name | ast.Call) for node in ast.walk(value)):
        return False
    return any(
        isinstance(node, ast.Constant) and isinstance(node.value, int | float)
        for node in ast.walk(value)
    )


def policy_constants_in(tree: ast.Module) -> set[str]:
    """The constants of a module that are named after a limit and hold a number."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets: list[ast.expr] = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        if _is_number(node.value):
            found |= {target.id for target in targets if isinstance(target, ast.Name)}
    return {name for name in found if POLICY_NAME.match(name)}


def policy_constants() -> set[str]:
    return {
        f"{source.name}.{name}"
        for source in source_files()
        if in_agent_code(source)
        for name in policy_constants_in(source.tree)
    }


RULE = Rule(
    name="a limit of an agent is configuration",
    advice="move these numbers to the workflow definition or the settings",
    baseline_name="POLICY_CONSTANTS",
    find=lambda: each_once(policy_constants()),
    baseline=each_once(POLICY_CONSTANTS),
)
