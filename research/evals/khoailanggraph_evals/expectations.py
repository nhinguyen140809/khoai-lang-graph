"""Checks what a case expects against the project that its run ended with."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from khoailanggraph_evals.cases import ItemsExpectation, StepsExpectation

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from khoailanggraph_evals.cases import Case

SUPERSEDED = "superseded"


def current_items(project: Mapping[str, Any], *kinds: str) -> list[Mapping[str, Any]]:
    """The items of these kinds that no newer item has replaced."""
    return [
        item
        for item in project["items"]
        if item["kind"] in kinds and item["review_status"] != SUPERSEDED
    ]


def _texts(value: object) -> Iterator[str]:
    """Every text inside a JSON value."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for part in value.values():
            yield from _texts(part)
    elif isinstance(value, list):
        for part in value:
            yield from _texts(part)


def _count_items(expectation: ItemsExpectation, project: Mapping[str, Any]) -> int:
    patterns = [re.compile(pattern, re.IGNORECASE) for pattern in expectation.matching]
    texts = [
        "\n".join(_texts({k: v for k, v in i["content"].items() if k not in expectation.ignoring}))
        for i in current_items(project, *expectation.items)
    ]
    return sum(any(pattern.search(text) for pattern in patterns) for text in texts)


def _count_steps(expectation: StepsExpectation, project: Mapping[str, Any]) -> int:
    runs = project["runs"]
    if expectation.run is not None:
        runs = runs[expectation.run - 1 : expectation.run]
    steps = [step for run in runs for step in project["steps"][run["id"]]]
    return sum(step["node"] == expectation.steps for step in steps)


def missed(case: Case, project: Mapping[str, Any]) -> list[str]:
    """The names of the expectations that the project does not meet."""
    names = []
    for expectation in case.expect:
        if isinstance(expectation, ItemsExpectation):
            count = _count_items(expectation, project)
        else:
            count = _count_steps(expectation, project)
        if not expectation.allows(count):
            names.append(expectation.name)
    return names
