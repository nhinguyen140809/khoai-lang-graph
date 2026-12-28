"""What a persona knows in an interview: what its group said in the research documents."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.items import (
    PersonaContent,
    StakeholderObservationContent,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.kinds import (
    RESEARCH_CORPUS,
    STAKEHOLDER_OBSERVATION,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import project_items
from khoailanggraph.shared.agents.context import EMPTY_INPUT

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import (
        EntryReader,
        ItemRecord,
    )
    from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
        AgentSettings,
    )


def persona_knowledge(
    entries: EntryReader, project_id: str, persona: ItemRecord, limits: AgentSettings
) -> str:
    """What the persona knows from research, besides its own profile: what the stakeholder group it
    is built from said in the research documents, one line for each observation. The observations
    the persona is grounded in come first. Without mined observations the persona has only its
    profile."""
    records = project_items(entries, project_id, RESEARCH_CORPUS, STAKEHOLDER_OBSERVATION)
    if not records:
        return EMPTY_INPUT
    grounded = set(content_of(persona, PersonaContent).grounded_in)
    observations = [
        (record["key"], content_of(record, StakeholderObservationContent)) for record in records
    ]
    groups = {observation.stakeholder_name for key, observation in observations if key in grounded}
    own = [observation for key, observation in observations if key in grounded]
    others = [
        observation
        for key, observation in observations
        if key not in grounded and observation.stakeholder_name in groups
    ]
    lines = [
        f"- {observation.stakeholder_name}, judging by {observation.dimension}: "
        f'{observation.description} In a research document: "{observation.evidence}"'
        for observation in [*own, *others][: limits.persona_max_knowledge_lines]
    ]
    return "\n".join(lines)[: limits.persona_max_knowledge_chars] or EMPTY_INPUT
