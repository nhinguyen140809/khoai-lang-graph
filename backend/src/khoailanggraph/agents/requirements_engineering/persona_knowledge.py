"""What a persona knows in an interview: what its group said in the research documents."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.agents.requirements_engineering.kinds import (
    RESEARCH_CORPUS,
    STAKEHOLDER_OBSERVATION,
)
from khoailanggraph.agents.requirements_engineering.live_items import project_items

if TYPE_CHECKING:
    from khoailanggraph.agents.requirements_engineering.ports import EntryReader, ItemRecord
    from khoailanggraph.agents.requirements_engineering.state import REState
    from khoailanggraph.settings import AgentSettings


def persona_knowledge(
    state: REState, entries: EntryReader, persona: ItemRecord, limits: AgentSettings
) -> str:
    """What the persona knows from research, besides its own profile: what the stakeholder group it
    is built from said in the research documents, one line for each observation. The observations
    the persona is grounded in come first. Without mined observations the persona has only its
    profile."""
    records = project_items(entries, state["project_id"], RESEARCH_CORPUS, STAKEHOLDER_OBSERVATION)
    if not records:
        return "(none)"
    grounded_in = persona["content"].get("grounded_in")
    grounded = set(grounded_in) if isinstance(grounded_in, list) else set()
    groups = {
        str(record["content"]["stakeholder_name"])
        for record in records
        if record["key"] in grounded
    }
    own = [record for record in records if record["key"] in grounded]
    others = [
        record
        for record in records
        if record["key"] not in grounded and str(record["content"]["stakeholder_name"]) in groups
    ]
    lines: list[str] = []
    for record in [*own, *others][: limits.persona_max_knowledge_lines]:
        content = record["content"]
        lines.append(
            f"- {content['stakeholder_name']}, judging by {content['dimension']}: "
            f'{content["description"]} In a research document: "{content["evidence"]}"'
        )
    return "\n".join(lines)[: limits.persona_max_knowledge_chars] or "(none)"
