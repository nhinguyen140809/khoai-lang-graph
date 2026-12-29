"""The stakeholder groups that the mining finds in the research documents, and what it reports
about each document."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.items import StakeholderObservationContent
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.shared.texts.plain_text import collapse_whitespace, comparable_text

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import ItemRecord


def reading_report(readings: Sequence[tuple[str, str]]) -> str:
    """One message for the whole mining step: what was found in each document, under its title.

    A single document gives one line; several give one bullet each, so the user can tell which
    document each finding is about."""
    lines = [
        f"**{title.replace('*', '').strip() or 'Document'}**: {report.strip()}"
        for title, report in readings
    ]
    return lines[0] if len(lines) == 1 else "\n".join(f"- {line}" for line in lines)


def group_name(name: str, known: list[str]) -> str:
    """The name of a stakeholder group as the earlier documents wrote it: a name that differs
    from a known one only in case or spacing is that one; any other, with its spacing tidied."""
    return next(
        (existing for existing in known if comparable_text(existing) == comparable_text(name)),
        collapse_whitespace(name),
    )


def mined_before(read_before: Sequence[ItemRecord]) -> tuple[set[str], list[str]]:
    """The documents that earlier rounds mined, and the stakeholder groups that their
    observations name, each once."""
    observed = [content_of(entry, StakeholderObservationContent) for entry in read_before]
    return (
        {observation.source for observation in observed},
        list(dict.fromkeys(observation.stakeholder_name for observation in observed)),
    )
