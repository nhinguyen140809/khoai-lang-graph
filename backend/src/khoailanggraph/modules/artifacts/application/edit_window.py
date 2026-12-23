"""When a user may change a document: only while a review that allows edits waits for them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.shared.types.errors import invalid_state

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.artifacts.application.ports import OpenReviews


async def check_edits_open(open_reviews: OpenReviews, project_id: UUID, artifact_id: UUID) -> None:
    """Refuse with `409 invalid_state` a change of an artifact that no waiting review opens to
    edits."""
    if not await open_reviews.allow_edits_of(project_id, artifact_id):
        raise invalid_state(messages.EDITS_NOT_OPEN)
