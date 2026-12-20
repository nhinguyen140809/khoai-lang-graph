"""Checks of the personas that the persona generator drafted, against the mined observations.

A persona enters the store only when what it cites is the record word for word: a group that names
an observation that does not exist loses that key, and a persona that alters a quote fails the
step.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

import structlog

if TYPE_CHECKING:
    from khoailanggraph.agents.requirements_engineering.outputs import GeneratorOutputV2
    from khoailanggraph.agents.requirements_engineering.ports import ItemRecord

logger = structlog.get_logger(__name__)


def check_groups(
    draft: GeneratorOutputV2,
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
    persona: Any,  # noqa: ANN401 - older than the rule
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
        content = cast("dict[str, Any]", record["content"])
        if entry.quote != str(content["evidence"]):
            msg = f"persona '{persona.name}' altered the evidence quote of {entry.observation}"
            raise ValueError(msg)
        if entry.source != str(content["source"]):
            msg = (
                f"persona '{persona.name}' names source '{entry.source}' but "
                f"{entry.observation} was mined from '{content['source']}'"
            )
            raise ValueError(msg)
    for key in persona.grounded_in:
        if key not in known_observations:
            msg = f"persona '{persona.name}' is grounded in unknown observation '{key}'"
            raise ValueError(msg)
