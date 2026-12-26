"""The directives of a run, kept in the database with the step that issued each one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.infrastructure.tables import DirectiveRow
from khoailanggraph.modules.workflow import DirectiveSink, NodeId
from khoailanggraph.shared.database.json_bytes import json_bytes, read_objects
from khoailanggraph.shared.random_ids import UUID, new_id
from khoailanggraph.shared.types.aggregate_ids import RunId

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.workflow import (
        ArtifactDirectiveRecord,
        DirectiveItem,
        DirectiveKind,
        DirectiveSource,
    )


class SqlDirectiveSink(DirectiveSink):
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
        decision_id: UUID | None = None,
    ) -> str:
        """Store a directive issued by the current step, or by the user with `decision_id`, and
        return its id."""
        row = DirectiveRow(
            id=new_id(),
            run_id=RunId(UUID(run_id)),
            kind=kind,
            issued_by_step_id=self.step_id(),
            human_decision_id=decision_id,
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
