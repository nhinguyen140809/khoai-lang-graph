"""What a run that continues the work of a project begins with: references to its documents."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow import StagedEntryReader, next_persona, project_document_refs

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.staged_entries import StagedEntryLookup
    from khoailanggraph.modules.workflow import ItemRecord, REState, REStateUpdate
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


def project_refs(entries: StagedEntryLookup, project_id: ProjectId) -> REStateUpdate:
    """The state fields that refer to the documents the project holds now, as `entries` reads
    them."""
    return project_document_refs(StagedEntryReader(entries), str(project_id))


def heard_persona(state: REState, entries: StagedEntryLookup) -> ItemRecord | None:
    """The persona that an interview step hears, as `entries` reads the project."""
    return next_persona(state, StagedEntryReader(entries))
