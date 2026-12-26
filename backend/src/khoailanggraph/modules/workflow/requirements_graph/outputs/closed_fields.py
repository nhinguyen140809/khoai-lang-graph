"""The fields of the answers of the agents that take a value of a list: a value list of the
definition, or the terms of the plan of the run."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as definition,
)
from khoailanggraph.shared.agents.closed_fields import ClosedField, NoneFits
from khoailanggraph.shared.texts.vocabulary import Vocabulary

if TYPE_CHECKING:
    from collections.abc import Iterable


def _value_list(name: str) -> Vocabulary:
    return Vocabulary(
        tuple(
            str(entry["key"])
            for entry in definition.latest_definition().documents.value_lists().get(name, [])
        )
    )


def corpus_fields() -> tuple[ClosedField, ...]:
    """What the corpus builder chooses for each source."""
    return (ClosedField("sources.source_type", _value_list("source_type")),)


def persona_fields(stakeholder_types: Iterable[str]) -> tuple[ClosedField, ...]:
    """The types of stakeholders of the plan: a persona of another type has no place in it."""
    planned = Vocabulary(tuple(stakeholder_types))
    return (
        ClosedField("uncovered_stakeholder_types", planned, NoneFits.DROP_ENTRY),
        ClosedField("personas.stakeholder_type", planned, NoneFits.DROP_ENTRY),
    )


def analysis_fields(topics: Iterable[str]) -> tuple[ClosedField, ...]:
    """The topic of the plan that a raw requirement is about, and the quality of a requirement."""
    quality = _value_list("quality_category")
    return (
        ClosedField("raw_requirements.topic", Vocabulary(tuple(topics)), NoneFits.LEAVE_EMPTY),
        ClosedField("analyzed_requirements.quality_category", quality, NoneFits.LEAVE_EMPTY),
    )


def specification_fields() -> tuple[ClosedField, ...]:
    """The quality that a requirement of the specification is about."""
    quality = _value_list("quality_category")
    return (ClosedField("requirements.quality_category", quality, NoneFits.LEAVE_EMPTY),)


# The category of an issue that arose at none of the stages of the work.
NO_STAGE = "other"


def validation_fields() -> tuple[ClosedField, ...]:
    """How a check came out, and the part of the work that an issue is about."""
    return (
        # A check whose result nobody can read did not pass.
        ClosedField("checks.result", _value_list("check_result"), last_resort="failed"),
        # An issue that the model files under no stage of the work is kept, under the value for
        # none of them, so that one wrong word does not stop the run.
        ClosedField("issues.category", _value_list("validation_category"), last_resort=NO_STAGE),
    )
