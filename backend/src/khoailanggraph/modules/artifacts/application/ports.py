"""What the artifacts need from outside the module."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from uuid import UUID


class OpenReviews(Protocol):
    """The reviews of the runs of a project that wait for the user."""

    async def allow_edits_of(self, project_id: UUID, artifact_id: UUID) -> bool:
        """Whether a review that waits for the user in the project allows edits and lists the
        artifact."""
        ...
