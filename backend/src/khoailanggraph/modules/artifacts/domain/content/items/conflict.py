"""Content of a conflict item, mirroring its v1 content schema."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.artifacts.domain.content.issues import IssueSeverity, IssueStatus
from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey


class ConflictContent(BaseModel):
    """Two or more requirements, or the wishes of two or more personas, that
    cannot all hold.

    `conflict_type` takes one value of the conflict_type list of the workflow
    definition. The requirements in conflict (`concerns`), the personas on the
    sides (`involves`) and the answer that settled it (`resolved_by`) are
    trace links.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    description: str
    conflict_type: ListedKey
    severity: IssueSeverity
    proposed_resolutions: list[str]
    status: IssueStatus
    resolution: str | None
    resolution_strategy: str | None = None
