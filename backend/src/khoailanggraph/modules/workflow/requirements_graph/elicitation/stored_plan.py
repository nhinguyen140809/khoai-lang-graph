"""The elicitation plan of a project, as the nodes read it back from the store.

A plan is stored as the JSON content of its artifact. The nodes read only some of its fields, and
a plan written by an older version may lack a field that a newer one has, or break a rule that the
planner now follows (such as the length of a stakeholder type). So the plan is not parsed with the
model that the planner writes: only the fields read here are checked, each where it is present.
"""

# No `from __future__ import annotations`: pydantic reads these annotations at run time, and with
# the future import Python would count a key of a `total=False` shape as required.
from collections.abc import Mapping
from typing import TypedDict

from pydantic import TypeAdapter

from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import ReadingStep


class StoredDataToCollect(TypedDict):
    """The data that an interview brings back for one topic of the plan."""

    topic: str
    needed: list[str]


class StoredPersonaAspect(TypedDict):
    """An aspect of the project that every persona is scored on, from 1 to 5."""

    key: str
    title: str
    description: str
    low: str
    high: str


class StoredPlan(TypedDict, total=False):
    """The fields of a stored plan that the nodes read; a field that the plan lacks is absent."""

    topics: list[str]
    stakeholder_types: list[str]
    opening_questions: list[str]
    data_to_collect: list[StoredDataToCollect]
    stopping_conditions: list[str]
    persona_aspects: list[StoredPersonaAspect]


_STORED_PLAN = TypeAdapter(StoredPlan)


def stored_plan_of(content: Mapping[str, object]) -> StoredPlan:
    """The fields that the nodes read of the content of a stored plan; the others are left out."""
    return _STORED_PLAN.validate_python(content)


def read_stored_plan(step: ReadingStep) -> StoredPlan | None:
    """The plan of the project of the step, or None when the project has no plan yet."""
    record = step.entries.read_artifact(step.project_id, kinds.ELICITATION_PLAN)
    return None if record is None else stored_plan_of(record["content"])
