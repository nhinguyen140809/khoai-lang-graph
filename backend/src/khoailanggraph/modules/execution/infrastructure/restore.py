"""Bringing the documents of a project back to the point a retry starts from.

The steps after the chosen one changed documents that the state saved before it knows nothing
about. Before the new run starts, the documents are set back to how they were before those steps,
and the trace links that those steps wrote are removed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.artifacts import restore_documents_before_steps
from khoailanggraph.modules.runs.infrastructure.tables import RunStepRow
from khoailanggraph.modules.trace_links import remove_links_of_steps

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.database.origin import Origin
    from khoailanggraph.shared.types.aggregate_ids import ProjectId


def bring_back(session: Session, project_id: ProjectId, from_step: RunStepRow, by: Origin) -> None:
    """Set the documents of the project back to how they were before `from_step` ran."""
    later = set(
        session.scalars(
            select(RunStepRow.id).where(
                RunStepRow.run_id == from_step.run_id,
                RunStepRow.sequence >= from_step.sequence,
            )
        )
    )
    restore_documents_before_steps(session, project_id, later, by)
    # The links that a replayed step wrote describe documents that were put back. A link that a
    # later step removed is not brought back, because a link keeps no record of the step that
    # removed it; the coverage view reports the gap instead.
    remove_links_of_steps(session, project_id, later)


__all__ = ["bring_back"]
