"""Checks of the personas that the persona generator drafted, against the mined observations.

A persona enters the store only when what it cites is the record word for word: a group that names
an observation that does not exist loses that key, and a persona that alters a quote fails the
step.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from khoailanggraph.modules.artifacts.domain.content.faces import age_tag_of, sanitize_face
from khoailanggraph.modules.artifacts.domain.content.items import StakeholderObservationContent
from khoailanggraph.modules.artifacts.domain.content.items.persona import InterviewStatus
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.modules.workflow.requirements_graph.outputs.persona_outputs import (
        NewPersonaV2,
        PersonaProfile,
        PersonaSetOutput,
    )

logger = structlog.get_logger(__name__)

# The headings of the groups of characteristics of a persona, by the tier of the aspect: the
# aspects that the system defines for every persona, and the ones that the plan adds.
ASPECT_GROUP_TITLES = {
    "system": "Standard characteristics",
    "plan": "Characteristics for this project",
}


def check_groups(
    draft: PersonaSetOutput,
    known_observations: dict[str, ItemRecord],
) -> None:
    """A group keeps only observation keys that exist; unknown ones are dropped.

    The model sometimes cites a key it invented (INTENT-01) when the corpus is
    thin; dropping the key keeps the run alive instead of failing at the
    generator, and the warning names what was dropped."""
    kept_groups = []
    for group in draft.stakeholder_groups:
        valid = [key for key in group.observations if key in known_observations]
        dropped = [key for key in group.observations if key not in known_observations]
        if dropped:
            logger.warning(
                "persona group keys dropped",
                group=group.name,
                dropped=dropped,
                kept=valid,
            )
        group.observations = valid
        if valid:
            kept_groups.append(group)
    draft.stakeholder_groups = kept_groups


def check_persona_grounding(
    persona: NewPersonaV2,
    known_observations: dict[str, ItemRecord],
) -> None:
    """A persona's evidence is the mined record, word for word, and its
    `grounded_in` keys exist: nothing invented reaches the store."""
    if not persona.evidence:
        msg = f"persona '{persona.name}' carries no evidence"
        raise ValueError(msg)
    for entry in persona.evidence:
        record = known_observations.get(entry.observation)
        if record is None:
            msg = f"persona '{persona.name}' cites unknown observation key '{entry.observation}'"
            raise ValueError(msg)
        observation = content_of(record, StakeholderObservationContent)
        if entry.quote != observation.evidence:
            msg = f"persona '{persona.name}' altered the evidence quote of {entry.observation}"
            raise ValueError(msg)
        if entry.source != observation.source:
            msg = (
                f"persona '{persona.name}' names source '{entry.source}' but "
                f"{entry.observation} was mined from '{observation.source}'"
            )
            raise ValueError(msg)
    for key in persona.grounded_in:
        if key not in known_observations:
            msg = f"persona '{persona.name}' is grounded in unknown observation '{key}'"
            raise ValueError(msg)


def keep_grounded(persona: NewPersonaV2, known_observations: dict[str, ItemRecord]) -> bool:
    """Keep only what the persona cites of the observations that exist, and say whether evidence is
    left. The model sometimes cites a key it invented when the corpus is thin; a quote that drifted
    from a real observation still fails the step."""
    kept = [entry for entry in persona.evidence if entry.observation in known_observations]
    if len(kept) < len(persona.evidence):
        logger.warning(
            "persona evidence dropped: unknown observation",
            persona=persona.name,
            observations=[entry.observation for entry in persona.evidence if entry not in kept],
        )
    persona.evidence = kept
    persona.grounded_in = [key for key in persona.grounded_in if key in known_observations]
    if not kept:
        logger.warning("persona skipped: no grounded evidence", persona=persona.name)
        return False
    check_persona_grounding(persona, known_observations)
    return True


def quoted_evidence(
    persona: PersonaProfile, known_observations: Mapping[str, ItemRecord]
) -> list[dict[str, str]]:
    """The evidence of a persona that names its observations by key: the quote and the document
    of each, as the mined record holds them, so that no quote is copied by hand."""
    evidence = []
    for key in persona.grounded_in:
        observation = content_of(known_observations[key], StakeholderObservationContent)
        evidence.append(
            {"observation": key, "source": observation.source, "quote": observation.evidence}
        )
    return evidence


def persona_content(
    persona: PersonaProfile, aspects: Sequence[Mapping[str, str]]
) -> dict[str, object]:
    """The content of the item of a drafted persona: its face as far as the catalog holds it, and
    its scores with the titles of the aspects."""
    content: dict[str, object] = persona.model_dump(mode="json", exclude={"ref", "supersedes"})
    # A face choice that the model invented, or that does not fit the age of the persona, is
    # dropped: the seed of the item draws that part.
    face, dropped = (
        sanitize_face(persona.face, age_tag_of(persona.age_range))
        if persona.face is not None
        else (None, [])
    )
    for note in dropped:
        logger.warning("face choice dropped", persona=persona.name, note=note)
    content["face"] = face.model_dump(mode="json") if face is not None else None
    # The trait as the user reads it comes from the aspect, not from the model.
    titles = {entry["key"]: entry["title"] for entry in aspects}
    groups = {entry["key"]: ASPECT_GROUP_TITLES.get(entry["tier"]) for entry in aspects}
    content["scores"] = [
        {
            **score.model_dump(mode="json"),
            "title": titles.get(score.aspect, score.aspect),
            "group": groups.get(score.aspect),
        }
        for score in persona.scores
    ]
    content["interview_status"] = InterviewStatus.NOT_STARTED
    return content
