"""The directives of a run, kept in the database with the step that issued each one."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.runs.application.run_state.run_directive_sink import RunDirectiveSink
from khoailanggraph.modules.runs.infrastructure.tables import DirectiveRow
from khoailanggraph.modules.workflow import DirectiveSink
from khoailanggraph.shared.database.json_bytes import json_bytes, read_objects
from khoailanggraph.shared.ids.random_ids import UUID, new_id
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.kernel.node_id import NodeId

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.workflow import ArtifactDirectiveRecord
    from khoailanggraph.shared.kernel.directive_item import DirectiveItem
    from khoailanggraph.shared.kernel.directive_kind import DirectiveKind
    from khoailanggraph.shared.kernel.directive_source import DirectiveSource


def _no_step() -> UUID | None:
    return None


class DirectiveStore(RunDirectiveSink, DirectiveSink, Protocol):
    """The directives of the runs as both sides use them: the workflow issues and reads them, and
    the runs record which step received each one."""


class SqlDirectiveStore(DirectiveStore):
    """Records the directives that the nodes issue, with the step that issued them."""

    def __init__(self, session: Session, step_id: Callable[[], UUID | None]) -> None:
        self.session = session
        self.step_id = step_id

    def create_directive(  # noqa: PLR0913 - older than the rule
        self,
        run_id: str,
        kind: DirectiveKind,
        *,
        target_node: NodeId,
        source: DirectiveSource,
        iteration: int,
        instruction: str,
        items: list[DirectiveItem],
        decision_id: str | None = None,
    ) -> str:
        """Store a directive issued by the current step, or by the user with `decision_id`, and
        return its id."""
        row = DirectiveRow(
            id=new_id(),
            run_id=RunId(UUID(run_id)),
            kind=kind,
            # A decision of the user issues its directive; no step does.
            issued_by_step_id=self.step_id() if decision_id is None else None,
            human_decision_id=None if decision_id is None else UUID(decision_id),
            target_node=target_node,
            source=source,
            iteration=iteration,
            instruction=instruction,
            items_json=json_bytes(items),
            details_json=json_bytes({}),
        )
        self.session.add(row)
        self.session.flush()
        return str(row.id)

    def read_directive(self, directive_id: str) -> ArtifactDirectiveRecord | None:
        """The directive with this id as the nodes read it, or None when there is none."""
        row = self.session.get(DirectiveRow, UUID(directive_id))
        if row is None:
            return None
        return {
            "id": str(row.id),
            "kind": row.kind,
            "source": row.source,
            "target_node": NodeId(row.target_node),
            "iteration": row.iteration,
            "instruction": row.instruction,
            "item_ids": [str(entry["item_id"]) for entry in read_objects(row.items_json)],
            "consumed": row.consumed_by_step_id is not None,
        }

    def mark_received(self, directive_ids: Sequence[str], step_id: UUID | None) -> None:
        """See the port."""
        for directive_id in directive_ids:
            row = self.session.get(DirectiveRow, UUID(directive_id))
            if row is not None and row.consumed_by_step_id is None:
                row.consumed_by_step_id = step_id


def run_directive_sink(
    session: Session, issuing_step: Callable[[], UUID | None] = _no_step
) -> DirectiveStore:
    """The directives of the runs through a synchronous session; a directive created through it
    is issued by the step that `issuing_step` names when it is created, else by no step."""
    return SqlDirectiveStore(session, issuing_step)
