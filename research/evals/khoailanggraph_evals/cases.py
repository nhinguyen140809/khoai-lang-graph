"""The cases: what a user says and decides in a project, and what the result must hold.

One file of `cases/` is one case, named by its `id`, so a case is added, changed or removed without
touching another file or any code.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from khoailanggraph.modules.workflow import NodeId
from khoailanggraph_evals.model import DataModel, digest_of, load_yaml

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path


def _compiles(pattern: str) -> str:
    try:
        re.compile(pattern)
    except re.error as error:
        msg = f"not a regular expression: {pattern!r} ({error})"
        raise ValueError(msg) from error
    return pattern


# A regular expression that is searched without regard to case.
Pattern = Annotated[str, AfterValidator(_compiles)]


class Answer(DataModel):
    """What the user answers to each question whose words match `question`."""

    question: Pattern
    text: str


class Decision(DataModel):
    """What the user does when the run stops at `checkpoint` for the `visit`-th time.

    A run stops only at the checkpoints that the case names. At a visit without a decision, and for
    a question without an answer, the proposal of the app is taken."""

    checkpoint: NodeId
    visit: int = Field(default=1, ge=1)
    option: str | None = None
    feedback: str | None = None
    answers: tuple[Answer, ...] = ()


class _Count(DataModel):
    """How often something is found: at least `min` times, and at most `max` times if it is set."""

    name: str
    min: int = Field(default=1, ge=0)
    max: int | None = Field(default=None, ge=0)
    # The issue that a failure of this expectation belongs to, when it is known.
    issue: int | None = None

    @model_validator(mode="after")
    def _range(self) -> _Count:
        if self.max is not None and self.max < self.min:
            msg = f"{self.name}: max is below min"
            raise ValueError(msg)
        return self

    def allows(self, count: int) -> bool:
        """Whether so many is as expected."""
        return self.min <= count and (self.max is None or count <= self.max)


class ItemsExpectation(_Count):
    """Counts the current items of the kinds `items` whose text matches one of `matching`."""

    items: tuple[str, ...] = Field(min_length=1)
    matching: tuple[Pattern, ...] = Field(min_length=1)
    # The fields of an item whose text is not matched, such as a rationale that tells how an
    # earlier value was changed.
    ignoring: tuple[str, ...] = ()


class StepsExpectation(_Count):
    """Counts the steps of a node, in all runs of the case or in the `run`-th one: the idea starts
    the first run, each later message of the user starts one more."""

    steps: str
    run: int | None = Field(default=None, ge=1)


class Case(DataModel):
    """One project from its idea to its last message."""

    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    title: str
    sets: tuple[str, ...] = Field(min_length=1)
    # Why the case is in the set: what it is meant to show.
    purpose: str
    language: Literal["en", "vi"] = "en"
    idea: str = Field(min_length=1)
    decisions: tuple[Decision, ...] = ()
    # What the user sends after the run of the idea has ended, one message after another.
    messages: tuple[str, ...] = ()
    expect: tuple[ItemsExpectation | StepsExpectation, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> Case:
        names = [expectation.name for expectation in self.expect]
        visits = [(decision.checkpoint, decision.visit) for decision in self.decisions]
        if len(set(names)) < len(names) or len(set(visits)) < len(visits):
            msg = f"{self.id}: two expectations or two decisions are for the same thing"
            raise ValueError(msg)
        return self

    @property
    def checkpoints(self) -> list[str]:
        """The checkpoints at which the run stops."""
        return sorted({decision.checkpoint for decision in self.decisions})

    @property
    def input_digest(self) -> str:
        """The digest of what the run is given. Two runs are compared only when it is the same."""
        given = {"language", "idea", "decisions", "messages"}
        return digest_of(self.model_dump(mode="json", include=given))

    @property
    def expect_digest(self) -> str:
        """The digest of what the result is checked against."""
        return digest_of(self.model_dump(mode="json", include={"expect"}))


def load_cases(folder: Path) -> dict[str, Case]:
    """Every case of the folder by its id."""
    cases: dict[str, Case] = {}
    for path in sorted(folder.glob("*.yaml")):
        case = load_yaml(Case, path)
        if case.id != path.stem:
            msg = f"{path}: the id of the case is {case.id}, not the name of the file"
            raise ValueError(msg)
        cases[case.id] = case
    return cases


def select_cases(cases: dict[str, Case], names: Iterable[str]) -> list[Case]:
    """The cases that the names mean, each once: a name is a set or the id of a case."""
    chosen: dict[str, Case] = {}
    for name in names:
        found = [case for case in cases.values() if name == case.id or name in case.sets]
        if not found:
            msg = f"no set and no case is named {name!r}"
            raise ValueError(msg)
        chosen.update({case.id: case for case in found})
    return list(chosen.values())
