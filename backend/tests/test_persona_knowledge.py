"""The knowledge of a persona: what its stakeholder group said in the research documents."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from khoailanggraph.agents.requirements_engineering.persona_knowledge import persona_knowledge
from support.run_context import AGENT_LIMITS

if TYPE_CHECKING:
    from khoailanggraph.agents.requirements_engineering.state import REState


class _Corpus:
    """A research corpus that holds some of the observations, read the way a step reads it."""

    def __init__(self, records: list[dict[str, Any]]) -> None:
        self.records = records

    def read_artifact(self, _project_id: str, _kind: str) -> dict[str, Any]:
        return {"artifact_id": "corpus"}

    def read_items(self, _artifact_id: str) -> list[dict[str, Any]]:
        return self.records


def _observation(key: str, group: str, dimension: str, evidence: str) -> dict[str, Any]:
    return {
        "key": key,
        "kind": "stakeholder_observation",
        "review_status": "draft",
        "content": {
            "stakeholder_name": group,
            "dimension": dimension,
            "description": f"{group} in a survey.",
            "evidence": evidence,
            "source": "SRC-001",
        },
    }


RECORDS = {
    "i1": _observation(
        "OBS-001", "commuter students", "time to find a spot", "I circle for 15 minutes."
    ),
    "i2": _observation("OBS-002", "commuter students", "price", "Permits cost too much."),
    "i3": _observation(
        "OBS-003", "parking office staff", "enforcement", "We cannot check every lot."
    ),
}
PERSONA: Any = {"key": "PER-001", "content": {"grounded_in": ["OBS-001"]}}


def _knowledge(observations: list[str], persona: Any = PERSONA) -> str:
    state = cast("REState", {"project_id": "project-1"})
    corpus = _Corpus([RECORDS[item] for item in observations])
    return persona_knowledge(state, cast("Any", corpus), persona, AGENT_LIMITS)


def test_a_persona_knows_what_its_group_said_and_nothing_of_the_other_groups() -> None:
    knowledge = _knowledge(["i1", "i2", "i3"])

    assert "I circle for 15 minutes." in knowledge
    assert "Permits cost too much." in knowledge, (
        "the same group, though not the ones it is built on"
    )
    assert "We cannot check every lot." not in knowledge


def test_the_observations_it_is_built_on_come_first() -> None:
    knowledge = _knowledge(["i2", "i1"])

    assert knowledge.index("I circle") < knowledge.index("Permits cost")


def test_without_mined_observations_the_persona_has_only_its_profile() -> None:
    assert _knowledge([]) == "(none)"


def test_what_a_persona_knows_is_one_line_for_each_observation_and_never_carries_keys() -> None:
    knowledge = _knowledge(["i1", "i2"])

    assert len(knowledge.splitlines()) == 2
    assert "OBS-" not in knowledge
