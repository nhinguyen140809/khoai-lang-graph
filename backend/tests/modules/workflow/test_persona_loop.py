"""The persona generator as a loop: what its tools refuse, so that the model writes the call again
instead of failing the step."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from pydantic import ValidationError

from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.nodes.persona_generator_loop import (
    persona_drafts,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.persona_outputs import (
    persona_submission_for,
)
from khoailanggraph.modules.workflow.requirements_graph.personas.persona_set import (
    PersonaGrounds,
)

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import ItemRecord

QUOTE = "Commuters report circling lots for 10 to 15 minutes before giving up."

OBSERVATION: ItemRecord = {
    "item_id": "item-obs-7",
    "kind": kinds.STAKEHOLDER_OBSERVATION,
    "key": "OBS-007",
    "version": 1,
    "review_status": "draft",  # type: ignore[typeddict-item]
    "content": {
        "stakeholder_name": "commuter students",
        "description": "Students who drive to campus daily",
        "dimension": "spot-finding time",
        "evidence": QUOTE,
        "source": "SRC-002",
    },
    "links": [],
}

ASPECT = {
    "key": "pain_severity",
    "title": "Pain",
    "description": "How much it hurts",
    "low": "not at all",
    "high": "a lot",
    "tier": "system",
}

GROUNDS = PersonaGrounds({"OBS-007": OBSERVATION}, [ASPECT], ["Student"], [])


def _persona() -> dict[str, Any]:
    return {
        "ref": "p1",
        "name": "Maya",
        "stakeholder_type": "Student",
        "occupation": "Biology student",
        "age_range": "20-22",
        "evaluative_dimension": "spot-finding time",
        "grounded_in": ["OBS-007"],
        "background": "Drives in daily.",
        "typical_day": "She leaves at 7:30.",
        "expertise": "Parking on campus",
        "current_workarounds": ["Arrives early"],
        "vocabulary": ["circling"],
        "goals": ["Find a space"],
        "interests": [],
        "constraints": [],
        "priorities": [],
        "concerns": [],
        "behavioral_tendencies": "Plans ahead.",
        "scores": [{"aspect": "pain_severity", "score": 4, "rationale": "She circles daily."}],
    }


def test_a_persona_takes_no_quote_from_the_model() -> None:
    (persona,) = persona_drafts(GROUNDS, [])
    quoted = {
        **_persona(),
        "evidence": [{"observation": "OBS-007", "source": "SRC-002", "quote": QUOTE}],
    }

    with pytest.raises(ValidationError):
        persona.draft.model_validate(quoted)


def test_a_persona_names_only_the_given_observations_and_scores_every_aspect() -> None:
    (persona,) = persona_drafts(GROUNDS, [])

    with pytest.raises(ValidationError):
        persona.draft.model_validate({**_persona(), "grounded_in": ["OBS-404"]})
    with pytest.raises(ValidationError):
        persona.draft.model_validate({**_persona(), "scores": []})


def test_the_item_of_a_persona_keeps_its_observations_and_starts_its_interview() -> None:
    (persona,) = persona_drafts(GROUNDS, [])

    content = persona.content_of(persona.draft.model_validate(_persona()))

    assert content["grounded_in"] == ["OBS-007"]
    assert content["evidence"] == [{"observation": "OBS-007", "source": "SRC-002", "quote": QUOTE}]
    assert content["interview_status"] == "not_started"
    assert "ref" not in content


def test_the_hand_in_takes_groups_of_the_given_observations_only() -> None:
    frame = {
        "report": "I made one interviewee.",
        "selection_rationale": "One commuter.",
        "stakeholder_groups": [
            {
                "ref": "G1",
                "name": "Commuters",
                "description": "Drive in.",
                "observations": ["OBS-007"],
            }
        ],
        "uncovered_stakeholder_types": [],
        "agent_notes": [],
        "notes": [{"kind": "doing", "text": "I am grouping the observations."}],
    }
    submission = persona_submission_for(["OBS-007"], ["Student"])
    group: dict[str, Any] = {
        "ref": "G1",
        "name": "Commuters",
        "description": "Drive in.",
        "observations": ["OBS-999"],
    }

    assert submission.model_validate(frame).selection_rationale == "One commuter."
    with pytest.raises(ValidationError):
        submission.model_validate({**frame, "stakeholder_groups": [group]})
