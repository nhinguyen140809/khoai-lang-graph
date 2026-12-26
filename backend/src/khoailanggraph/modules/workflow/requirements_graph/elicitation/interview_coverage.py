"""What an interview still has to cover: the data items and assumptions of the plan, and which of
them the messages so far cover."""

from collections.abc import Sequence
from typing import TypedDict

from pydantic import TypeAdapter

from khoailanggraph.modules.artifacts.domain.content.items import AssumptionContent
from khoailanggraph.modules.artifacts.domain.content.items.assumption import (
    AssumptionValidationStatus,
)
from khoailanggraph.modules.workflow.application.ports import (
    ItemRecord,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    StoredPlan,
    read_stored_plan,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    ReadingStep,
)


def open_assumptions_lines(step: ReadingStep) -> str:
    """The assumptions the analysis took as true and nobody confirmed, one line each.

    The interviewer reads them, so that a round of interviews closes an assumption with the
    person who could settle it instead of leaving it unconfirmed for the whole project.
    """
    analysis = step.entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    if analysis is None:
        return ""
    assumptions = [
        (entry["key"], content_of(entry, AssumptionContent))
        for entry in live_items(step.entries, analysis)
        if entry["kind"] == kinds.ASSUMPTION
    ]
    lines = [
        f"{key} {assumption.statement} To confirm: {assumption.validation_plan}"
        for key, assumption in assumptions
        if assumption.validation_status is AssumptionValidationStatus.UNVERIFIED
        and assumption.validation_plan.strip()
    ]
    return "\n".join(lines)


def data_items_of(step: ReadingStep) -> list[str]:
    """The items of data that the plan of the project asks the interviews to bring back."""
    return plan_data_items(read_stored_plan(step))


def plan_data_items(plan: StoredPlan | None) -> list[str]:
    """Every item of the data that the plan asks the interviews to bring back, once, in the order of
    the plan."""
    items: list[str] = []
    for entry in [] if plan is None else plan.get("data_to_collect", []):
        items.extend(item for item in entry["needed"] if item not in items)
    return items


class DataCoverage(TypedDict):
    """An item of data of the plan, and whether an answer of the interview gave it."""

    data: str
    covered: bool


_COVERS = TypeAdapter(list[str])


def _covers_of(message: ItemRecord) -> list[str]:
    """The data of the plan that the judged answer gave; empty for a question."""
    return _COVERS.validate_python(message["content"].get("covers", []))


def coverage_lines(data_items: Sequence[str], messages: Sequence[ItemRecord]) -> str:
    """What the interview has brought back so far, one line for each item of data of the plan: the
    ones that an answer gave are ticked."""
    if not data_items:
        return "(the plan lists no data to collect)"
    covered = {item for message in messages for item in _covers_of(message)}
    return "\n".join(f"- [{'x' if item in covered else ' '}] {item}" for item in data_items)


def coverage_of(
    data_items: Sequence[str], messages: Sequence[ItemRecord], last: Sequence[str]
) -> list[DataCoverage]:
    """For each item of data of the plan, whether any answer of the interview gave it."""
    covered = {item for message in messages for item in _covers_of(message)}
    covered.update(last)
    return [{"data": item, "covered": item in covered} for item in data_items]


def plan_lines_of(plan: StoredPlan) -> str:
    """The plan as the interviewer reads it, one line each: the questions to open with, the topics
    with the data to bring back for each, and when to stop."""
    lines = [f"opening question: {question}" for question in plan.get("opening_questions", [])]
    needed = {entry["topic"]: entry["needed"] for entry in plan.get("data_to_collect", [])}
    for topic in plan.get("topics", []):
        lines.append(f"topic: {topic}")
        lines.extend(f"  data to collect: {item}" for item in needed.get(topic, []))
    lines.extend(f"stop when: {condition}" for condition in plan.get("stopping_conditions", []))
    return "\n".join(lines)
